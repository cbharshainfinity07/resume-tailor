"""Accounts and each person's saved work."""
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
import unicodedata
from contextlib import contextmanager

from .database import Down, Postgres, Sqlite

DAYS, MOST_JOBS, MOST_BYTES, SHORTEST, LONGEST = 30, 200, 25_000_000, 10, 200
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 3, "maxmem": 2 ** 26, "dklen": 32}


class AccountError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class Limiter:
    """Slows down password guessing. Counts are kept in memory, so restarting the server clears them."""

    def __init__(self, most: int, seconds: int):
        self.most, self.seconds, self.seen, self.lock = most, seconds, {}, threading.Lock()

    def _recent(self, key: str) -> list[float]:
        since = time.time() - self.seconds
        return [t for t in self.seen.get(key, []) if t > since]

    def check(self, key: str):
        with self.lock:
            if len(self._recent(key)) >= self.most:
                raise AccountError(f"Too many tries. Wait {self.seconds // 60} minutes, then try again.", 429)

    def add(self, key: str):
        with self.lock:
            if len(self.seen) > 10_000:
                self.seen = {k: v for k in self.seen if (v := self._recent(k))}
            self.seen[key] = [*self._recent(key), time.time()]

    def clear(self, key: str):
        with self.lock:
            self.seen.pop(key, None)


SCRAMBLING = threading.BoundedSemaphore(3)  # each one needs 32 MB for a moment


def _scramble(password: str, salt: bytes) -> bytes:
    with SCRAMBLING:
        return hashlib.scrypt(unicodedata.normalize("NFKC", password).encode(), salt=salt, **SCRYPT)


def _new_password(password: str) -> str:
    if not SHORTEST <= len(password) <= LONGEST:
        raise AccountError(f"Use a password with at least {SHORTEST} characters." if len(password) < SHORTEST else "That password is too long.")
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scramble(password, salt).hex()}"


def _matches(password: str, stored: str) -> bool:
    salt, wanted = stored.split(":")
    return len(password) <= LONGEST and hmac.compare_digest(_scramble(password, bytes.fromhex(salt)), bytes.fromhex(wanted))


def _email(email: str) -> str:
    email = email.strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s.]+", email) or not email.isprintable():
        raise AccountError("Enter a full email address, such as name@example.com.")
    return email


def _token(token: str) -> str:
    """Only this fingerprint is stored, so the file alone can't be used to sign in as someone."""
    return hashlib.sha256(token.encode()).hexdigest()


NOBODY = f"{'00' * 16}:{'00' * 32}"  # checked for unknown emails, so they take as long as known ones


class Accounts:
    def __init__(self, database: Sqlite | Postgres):
        self.database = database

    @contextmanager
    def _db(self):
        try:
            with self.database.open() as db:
                yield db
        except Down as e:
            raise AccountError("Accounts aren’t available right now. Try again in a minute.", 503) from e

    # ---- people ----
    def sign_up(self, email: str, password: str) -> tuple[dict, str]:
        email, stored = _email(email), _new_password(password)
        with self._db() as db:
            try:
                user = db.execute("insert into users (email, password, created) values (?, ?, ?) returning id", (email, stored, time.time())).fetchone()["id"]
            except self.database.Taken as e:
                raise AccountError("There’s already an account with that email. Sign in instead.") from e
            return {"id": user, "email": email}, self._session(db, user)

    def sign_in(self, email: str, password: str) -> tuple[dict, str]:
        email = _email(email)
        with self._db() as db:
            found = db.execute("select * from users where email = ?", (email,)).fetchone()
        if not _matches(password, found["password"] if found else NOBODY) or not found:
            raise AccountError("That email and password don’t match.", 403)
        with self._db() as db:
            db.execute("delete from sessions where expires < ?", (time.time(),))
            return {"id": found["id"], "email": email}, self._session(db, found["id"])

    def _session(self, db, user: int) -> str:
        token = secrets.token_urlsafe(32)
        db.execute("insert into sessions (token, person, expires) values (?, ?, ?)", (_token(token), user, time.time() + DAYS * 86400))
        return token

    def who(self, token: str) -> dict | None:
        if not token or self.database.unused():
            return None
        with self._db() as db:
            found = db.execute("select users.id, email from sessions join users on users.id = person where token = ? and expires > ?",
                               (_token(token), time.time())).fetchone()
        return dict(found) if found else None

    def sign_out(self, token: str):
        with self._db() as db:
            db.execute("delete from sessions where token = ?", (_token(token),))

    def confirm(self, user: int, password: str):
        with self._db() as db:
            found = db.execute("select password from users where id = ?", (user,)).fetchone()
        if not found or not _matches(password, found["password"]):
            raise AccountError("That isn’t your current password.", 403)

    def set_password(self, email: str, password: str, keep: str = ""):
        """Also signs out every other browser."""
        stored = _new_password(password)
        with self._db() as db:
            if not db.execute("update users set password = ? where email = ?", (stored, _email(email))).rowcount:
                raise AccountError("There’s no account with that email.")
            db.execute("delete from sessions where person = (select id from users where email = ?) and token != ?", (_email(email), _token(keep)))

    def delete(self, user: int):
        with self._db() as db:
            db.execute("delete from users where id = ?", (user,))

    # ---- saved work ----
    def save(self, user: int, resume: dict, newest: bool, job: dict | None, work: dict | None, file: str, name: str, data: bytes) -> bool:
        """Returns False, with nothing saved, when the original file has to be sent too."""
        with self._db() as db:
            self.database.hold(db, user)
            latest = db.execute("select file from resumes where person = ?", (user,)).fetchone()
            old = job and db.execute("select file from jobs where person = ? and id = ?", (user, job["id"])).fetchone()
            newest = newest or not latest
            if file and (newest or work):
                if data:
                    db.execute("""insert into files (person, id, name, data) values (?, ?, ?, ?)
                                  on conflict (person, id) do update set name = excluded.name, data = excluded.data""", (user, file, name, data))
                elif not db.execute("select 1 from files where person = ? and id = ?", (user, file)).fetchone():
                    return False
            if newest:
                db.execute("""insert into resumes (person, data, file) values (?, ?, ?)
                              on conflict (person) do update set data = excluded.data, file = excluded.file""", (user, json.dumps(resume), file or (latest["file"] if latest else None)))
            if job:
                self._room(db, user, 0 if old else 1)
                # A finished version stays until a newer one replaces it, even if the resume is edited in between.
                db.execute("""insert into jobs (person, id, data, work, file, updated) values (?, ?, ?, ?, ?, ?)
                              on conflict (person, id) do update set data = excluded.data, work = coalesce(excluded.work, jobs.work),
                              file = coalesce(excluded.file, jobs.file), updated = excluded.updated""",
                           (user, job["id"], json.dumps(job), json.dumps(work) if work else None,
                            (file or (old and old["file"]) or (latest["file"] if latest else None)) if work else None, time.time()))
            self._tidy(db, user)
            if db.execute("select coalesce(sum(length(data)), 0) as size from files where person = ?", (user,)).fetchone()["size"] > MOST_BYTES:
                raise AccountError("Your account is out of space for resume files. Remove some jobs in Results, or use a smaller file.")
        return True

    def _room(self, db, user: int, more: int):
        if more and db.execute("select count(*) as n from jobs where person = ?", (user,)).fetchone()["n"] + more > MOST_JOBS:
            raise AccountError(f"Your account can hold {MOST_JOBS} jobs. Remove some in Results first.")

    def _tidy(self, db, user: int):
        db.execute("""delete from files where person = ? and id not in (select file from resumes where person = ? and file is not null
                      union select file from jobs where person = ? and file is not null)""", (user,) * 3)

    def add_jobs(self, user: int, jobs: list[dict]):
        """Adds jobs checked before signing in. Ones already in the account stay as they are."""
        with self._db() as db:
            self.database.hold(db, user)
            have = {r["id"] for r in db.execute("select id from jobs where person = ?", (user,))}
            fresh = {j["id"]: j for j in jobs if j["id"] not in have}
            self._room(db, user, len(fresh))
            now = time.time()
            for n, (i, j) in enumerate(fresh.items()):
                db.execute("insert into jobs (person, id, data, updated) values (?, ?, ?, ?)", (user, i, json.dumps(j), now - n / 1000))

    def jobs(self, user: int) -> list[dict]:
        with self._db() as db:
            rows = db.execute("select id, data, work from jobs where person = ? order by updated desc", (user,)).fetchall()
        out = []
        for r in rows:
            work = json.loads(r["work"]) if r["work"] else {}
            out.append({**json.loads(r["data"]), "id": r["id"], "stage": "tailored" if work.get("plan") else "researched" if work else None})
        return out

    def _with_file(self, db, user: int, saved: str, file: str | None) -> dict:
        found = file and db.execute("select name, data from files where person = ? and id = ?", (user, file)).fetchone()
        return {**json.loads(saved), "file": {"name": found["name"], "data": found["data"]} if found else None}

    def resume(self, user: int) -> dict | None:
        with self._db() as db:
            r = db.execute("select data, file from resumes where person = ?", (user,)).fetchone()
            return self._with_file(db, user, r["data"], r["file"]) if r else None

    def work(self, user: int, job: str) -> dict | None:
        with self._db() as db:
            r = db.execute("select work, file from jobs where person = ? and id = ?", (user, job)).fetchone()
            return self._with_file(db, user, r["work"], r["file"]) if r and r["work"] else None

    def rename_job(self, user: int, job: str, to: str):
        with self._db() as db:
            self.database.hold(db, user)
            if not db.execute("select 1 from jobs where person = ? and id = ?", (user, to)).fetchone():
                db.execute("update jobs set id = ? where person = ? and id = ?", (to, user, job))

    def remove_job(self, user: int, job: str):
        with self._db() as db:
            db.execute("delete from jobs where person = ? and id = ?", (user, job))
            self._tidy(db, user)
