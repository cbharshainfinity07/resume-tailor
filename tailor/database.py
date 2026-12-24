"""Opens the accounts database: a SQLite file on this computer, or Postgres (such as Neon) online.

The same SQL runs on both. Values always go in as ? and are never written into the text.
"""
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

TABLES = """
create table if not exists users (id {id}, email text not null unique, password text not null, created double precision not null);
create table if not exists sessions (token text primary key, person integer not null references users on delete cascade, expires double precision not null);
create index if not exists sessions_person on sessions (person);
create table if not exists files (person integer not null references users on delete cascade, id text not null, name text not null, data {bytes} not null, primary key (person, id));
create table if not exists resumes (person integer primary key references users on delete cascade, data text not null, file text);
create table if not exists jobs (person integer not null references users on delete cascade, id text not null, data text not null, work text, file text, updated double precision not null, primary key (person, id))
"""


class Down(Exception):
    """The database can't be reached, or is full."""


class Sqlite:
    Taken = sqlite3.IntegrityError

    def __init__(self, path: Path):
        self.path, self.made, self.lock = Path(path), False, threading.Lock()

    def unused(self) -> bool:
        return not self.path.exists()

    @contextmanager
    def open(self):
        with self.lock:
            if not self.made:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                self.path.touch(mode=0o600)
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        try:
            db.row_factory = sqlite3.Row
            db.execute("pragma foreign_keys = on")
            db.execute("pragma secure_delete = on")  # deleted resumes are overwritten, not just unlinked
            if not self.made:
                db.executescript(TABLES.format(id="integer primary key autoincrement", bytes="blob"))
                self.made = True
            db.execute("begin immediate")
            try:
                yield db
            except BaseException:
                db.execute("rollback")
                raise
            db.execute("commit")
        finally:
            db.close()

    def hold(self, db, person: int):
        """Nothing to do: only one change runs at a time here."""


class _Postgres:
    """Lets the shared SQL, written with ?, run on Postgres."""

    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql: str, values=()):
        return self.conn.execute(sql.replace("?", "%s"), values)


class Postgres:
    def __init__(self, url: str):
        import psycopg
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        self.Taken, self.errors = psycopg.errors.UniqueViolation, psycopg.OperationalError
        # Neon sleeps when nobody is visiting, so each connection is checked before it's used.
        self.pool = ConnectionPool(url, min_size=0, max_size=5, max_idle=120, timeout=20, open=False,
                                   check=ConnectionPool.check_connection, kwargs={"row_factory": dict_row, "prepare_threshold": None})
        self.made, self.lock = False, threading.Lock()

    def unused(self) -> bool:
        return False

    @contextmanager
    def open(self):
        try:
            with self.lock:
                if not self.made:
                    self.pool.open()
                    with self.pool.connection() as conn:
                        for table in TABLES.format(id="integer generated always as identity primary key", bytes="bytea").split(";"):
                            conn.execute(table)
                    self.made = True
            with self.pool.connection() as conn:  # saves everything at the end, or nothing after an error
                yield _Postgres(conn)
        except self.errors as e:  # includes a full pool and a full disk
            raise Down from e

    def hold(self, db, person: int):
        """Makes two tabs saving at the same moment take turns."""
        db.execute("select id from users where id = ? for update", (person,))


def database(url: str, folder: Path):
    return Postgres(url) if url else Sqlite(folder / "accounts.db")
