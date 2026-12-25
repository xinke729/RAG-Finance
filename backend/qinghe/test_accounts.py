"""Run directly with the same interpreter used to serve the customer API."""
import os
import tempfile
import unittest
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient


class Accounts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "test.sqlite"
        from unittest.mock import patch
        import importlib.util
        with patch.dict(os.environ, QH_DB=str(path)):
            spec = importlib.util.spec_from_file_location("accounts_test", Path(__file__).with_name("accounts.py"))
            accounts = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(accounts)
        self.accounts = accounts
        self.app = FastAPI()
        self.app.include_router(accounts.router)

        @self.app.post("/ask")
        def ask(uid: int = Depends(accounts.current)):
            accounts.save(uid, "Q", "A", [{"text": "依据"}])
            return uid

        self.a = TestClient(self.app)
        self.b = TestClient(self.app)
        self.user = {"username": "Test_1", "password": "pass123456"}

    def test_access(self):
        a, b = self.a, self.b
        for r in (a.get("/api/me"), a.get("/api/history"), a.delete("/api/history"), a.post("/ask")):
            self.assertEqual(r.status_code, 401)
        r = a.post("/api/register", json=self.user)
        self.assertEqual(r.json(), {"username": "Test_1"})
        self.assertIn("HttpOnly", r.headers["set-cookie"])
        self.assertIn("samesite=strict", r.headers["set-cookie"].lower())
        self.assertEqual(b.post("/api/register", json=dict(self.user, username="test_1")).status_code, 409)
        uid = a.post("/ask").json()
        self.assertEqual(b.post("/api/register", json=dict(self.user, username="Test_2")).status_code, 200)
        self.assertEqual(b.get(f"/api/history?uid={uid}").json(), [])
        b.post("/ask")
        self.assertEqual(b.delete(f"/api/history?uid={uid}").status_code, 200)
        self.assertEqual(b.get("/api/history").json(), [])
        self.assertEqual(a.get("/api/history").json()[0]["refs"], [{"text": "依据"}])
        token = a.cookies.get("qh_session")
        a.post("/api/logout")
        a.cookies.set("qh_session", token)
        self.assertEqual(a.get("/api/history").status_code, 401)
        a.cookies.clear()
        self.assertEqual(a.post("/api/login", json=dict(self.user, password="wrongpass")).status_code, 401)
        self.assertEqual(a.post("/api/login", json=self.user).status_code, 200)
        self.assertEqual(len(a.get("/api/history").json()), 1)
        with self.accounts.connection() as db:
            db.execute("UPDATE sessions SET expires=0")
        self.assertEqual(a.get("/api/me").status_code, 401)

    def test_limits(self):
        a = self.a
        for name in ("z", "x'--", "z"*25):
            self.assertEqual(a.post("/api/register", json=dict(self.user, username=name)).status_code, 400)
        self.assertEqual(a.post("/api/register", json=dict(self.user, password="short")).status_code, 400)
        from unittest.mock import patch
        with patch.object(self.accounts, "_hash", return_value=b"x"):
            for _ in range(8):
                self.assertEqual(a.post("/api/login", json=self.user).status_code, 401)
            self.assertEqual(a.post("/api/login", json=self.user).status_code, 429)


if __name__ == "__main__":
    unittest.main()
