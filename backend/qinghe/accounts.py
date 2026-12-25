"""Local customer accounts. This database is separate from the legacy admin database."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from contextlib import contextmanager
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response

router = APIRouter(prefix="/api")
DB = Path(os.environ.get("QH_DB", Path.home() / ".qinghe" / "accounts.sqlite3"))
COOKIE = "qh_session"
TTL = 12 * 3600
_hash_slots = threading.BoundedSemaphore(2)
_lock = threading.Lock()
_attempts = defaultdict(deque)


@contextmanager
def connection():
    db = sqlite3.connect(DB, timeout=5)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            yield db
    finally:
        db.close()


def initialize():
    DB.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    DB.touch(mode=0o600, exist_ok=True)
    with connection() as db:
        db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY, name TEXT UNIQUE COLLATE NOCASE NOT NULL,
            salt BLOB NOT NULL, digest BLOB NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (
            digest BLOB PRIMARY KEY, uid INTEGER NOT NULL REFERENCES customers(id),
            expires INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS expiry ON sessions(expires);
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY, uid INTEGER NOT NULL REFERENCES customers(id),
            question TEXT NOT NULL, answer TEXT NOT NULL, refs TEXT NOT NULL,
            created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));
        CREATE INDEX IF NOT EXISTS by_customer ON history(uid, id);
        """)


initialize()


def _key(request):
    token = request.cookies.get(COOKIE, "")
    return hashlib.sha256(token.encode()).digest()


def _identity(request):
    if not request.cookies.get(COOKIE):
        return None
    with connection() as db:
        return db.execute("""SELECT c.id,c.name FROM sessions s
            JOIN customers c ON c.id=s.uid WHERE s.digest=? AND s.expires>?""",
            (_key(request), int(time.time()))).fetchone()


def optional(request: Request) -> int | None:
    row = _identity(request)
    return row[0] if row else None


def current(request: Request) -> int:
    uid = optional(request)
    if uid is None:
        raise HTTPException(401, "请先登录")
    return uid


@router.get("/me")
def me(request: Request):
    row = _identity(request)
    if not row:
        raise HTTPException(401, "请先登录")
    return {"username": row[1]}


def _credentials(request, payload):
    name = payload.get("username")
    password = payload.get("password")
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_]{3,24}", name):
        raise HTTPException(400, "用户名需为 3 至 24 位字母、数字或下划线")
    if not isinstance(password, str) or not 8 <= len(password) <= 72:
        raise HTTPException(400, "密码长度需为 8 至 72 位")
    host = request.client.host if request.client else "local"
    now = time.monotonic()
    with _lock:
        for key, queue in list(_attempts.items()):
            while queue and queue[0] <= now - 60:
                queue.popleft()
            if not queue:
                del _attempts[key]
        ip, user = _attempts[("host", host)], _attempts[("user", name.lower())]
        if len(ip) >= 30 or len(user) >= 8:
            raise HTTPException(429, "尝试过于频繁，请稍后再试", headers={"Retry-After": "60"})
        ip.append(now)
        user.append(now)
    return name, password


def _hash(password, salt):
    # Bound simultaneous memory-hard operations to about 128 MiB.
    with _hash_slots:
        return hashlib.scrypt(password.encode(), salt=salt, n=65536, r=8, p=2,
                              maxmem=96 * 1024 * 1024, dklen=32)


def _signin(request, response, db, uid, name):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute("DELETE FROM sessions WHERE expires<=? OR digest=?", (now, _key(request)))
    db.execute("INSERT INTO sessions VALUES(?,?,?)",
               (hashlib.sha256(token.encode()).digest(), uid, now + TTL))
    response.set_cookie(COOKIE, token, max_age=TTL, httponly=True,
                        samesite="strict", secure=request.url.scheme == "https")
    return {"username": name}


@router.post("/register")
def register(request: Request, response: Response, payload: dict):
    name, password = _credentials(request, payload)
    salt = secrets.token_bytes(16)
    digest = _hash(password, salt)
    with connection() as db:
        try:
            uid = db.execute("INSERT INTO customers(name,salt,digest) VALUES(?,?,?)",
                             (name, salt, digest)).lastrowid
        except sqlite3.IntegrityError:
            raise HTTPException(409, "用户名已被使用") from None
        return _signin(request, response, db, uid, name)


@router.post("/login")
def login(request: Request, response: Response, payload: dict):
    name, password = _credentials(request, payload)
    with connection() as db:
        row = db.execute("SELECT id,name,salt,digest FROM customers WHERE name=?", (name,)).fetchone()
        actual = _hash(password, row[2] if row else secrets.token_bytes(16))
        if not row or not hmac.compare_digest(actual, row[3]):
            raise HTTPException(401, "用户名或密码不正确")
        return _signin(request, response, db, row[0], row[1])


@router.post("/logout")
def logout(request: Request, response: Response):
    with connection() as db:
        db.execute("DELETE FROM sessions WHERE digest=?", (_key(request),))
    response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return {"ok": True}


def save(uid, question, answer, refs):
    with connection() as db:
        db.execute("INSERT INTO history(uid,question,answer,refs) VALUES(?,?,?,?)",
                   (uid, question, answer, json.dumps(refs, ensure_ascii=False)))
        db.execute("""DELETE FROM history WHERE uid=? AND id NOT IN
            (SELECT id FROM history WHERE uid=? ORDER BY id DESC LIMIT 100)""", (uid, uid))


@router.get("/history")
def history(uid: int = Depends(current)):
    with connection() as db:
        rows = db.execute("""SELECT id,question,answer,refs,created FROM history
            WHERE uid=? ORDER BY id DESC LIMIT 100""", (uid,))
        return [dict(id=i, question=q, answer=a, refs=json.loads(r), created=t)
                for i, q, a, r, t in rows]


@router.delete("/history")
def clear(uid: int = Depends(current)):
    with connection() as db:
        db.execute("DELETE FROM history WHERE uid=?", (uid,))
    return {"ok": True}
