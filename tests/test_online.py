"""How the app behaves on the internet. Each check starts a fresh copy of it with a host's settings."""
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import httpcore
import pymupdf
import pytest
from PIL import Image

from tailor.files import open_docx, prepare_photo
from tailor.pdf_layout import read_text
from tailor.sources import _PublicOnly

ROOT = Path(__file__).parent.parent
ONLINE = {"RENDER_EXTERNAL_HOSTNAME": "tailor.onrender.com", "RENDER_GIT_REPO_SLUG": "asha/resume-tailor", "DATABASE_URL": "postgresql://nobody@127.0.0.1:1/none?connect_timeout=1"}
CHECK = """
import json, os
import server
from fastapi.testclient import TestClient
web = TestClient(server.app, base_url="https://tailor.onrender.com")
other = TestClient(server.app, base_url="https://evil.example")
custom = {"X-Provider": "custom", "X-Model": "m", "X-Base-Url": "http://169.254.169.254/"}
server.account_api.store.database.pool.timeout = 1
many = [web.post("/api/projects/find", json={"link": ""}, headers={"CF-Connecting-IP": "203.0.113.5"}).status_code for _ in range(152)]
home = web.get("/")
print(json.dumps({
    "site": web.get("/api/site").json(), "health": other.get("/healthz").status_code, "wrong_host": other.get("/api/site").status_code,
    "localhost": web.get("/api/site", headers={"Host": "localhost"}).status_code,
    "hsts": home.headers.get("strict-transport-security"), "custom": web.post("/api/models", headers=custom).json()["error"],
    "too_big": web.post("/api/match", content=b"x", headers={"Content-Length": "60000000"}).status_code,
    "many": [many[0], many[-1]], "someone_else": web.post("/api/projects/find", json={"link": ""}, headers={"CF-Connecting-IP": "203.0.113.6"}).status_code,
    "no_database": web.post("/api/account/enter/signin", json={"email": "a@example.com", "password": "made-up-phrase"}).status_code,
    "still_works": web.get("/api/sample").status_code}))
"""


def run(code, **env):
    return subprocess.run([sys.executable, *code], cwd=ROOT, env={**os.environ, "PYTHONPATH": str(ROOT), **env}, capture_output=True, text=True, timeout=60)


def test_online_rules():
    r = run(["-c", CHECK], **ONLINE)
    assert r.returncode == 0, r.stderr[-2000:]
    got = json.loads(r.stdout.splitlines()[-1])
    assert "own computer" in got.pop("custom")
    assert got == {"site": {"public": True, "source": "https://github.com/asha/resume-tailor"}, "health": 200, "wrong_host": 400, "localhost": 400,
                   "hsts": "max-age=31536000", "too_big": 413, "many": [400, 429], "someone_else": 400, "no_database": 503, "still_works": 200}


def test_it_wont_start_online_without_a_database():
    r = run(["server.py"], **{**ONLINE, "DATABASE_URL": ""})
    assert r.returncode == 1 and "DATABASE_URL" in r.stderr


@pytest.mark.parametrize("host", ["127.0.0.1", "169.254.169.254", "10.0.0.1", "::1", "localhost"])
def test_private_addresses_are_never_opened(host):
    with pytest.raises(httpcore.ConnectError, match="public"):
        _PublicOnly().connect_tcp(host, 80)


def test_files_that_would_use_too_much_memory_are_refused():
    box = io.BytesIO()
    with zipfile.ZipFile(box, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"0" * 101_000_000)
    with pytest.raises(ValueError):
        open_docx(box.getvalue())
    doc = pymupdf.open()
    for _ in range(21):
        doc.new_page()
    with pytest.raises(ValueError):
        read_text(doc.tobytes())
    box = io.BytesIO()
    Image.new("1", (6000, 6000)).save(box, "PNG")
    with pytest.raises(ValueError):
        prepare_photo(box.getvalue())


def test_a_large_phone_photo_is_shrunk():
    box, sideways = io.BytesIO(), Image.Exif()
    sideways[274] = 6
    Image.new("RGB", (8000, 6000), "white").save(box, "JPEG", exif=sideways)
    assert Image.open(io.BytesIO(prepare_photo(box.getvalue()))).size == (1500, 2000)
