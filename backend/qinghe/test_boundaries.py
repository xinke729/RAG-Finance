"""清禾银行公开问答 / 账号边界的黑盒验收测试。

运行方式（拷回正式工程、与本文件同一目录执行）：
    QH_LEXICAL=1 python -m unittest test_boundaries -v

约定：
- 只用 FastAPI TestClient 从 HTTP 层断言，不直接调用业务函数。
- QH_DB 指向本进程新建的临时目录，绝不触碰真实 ~/.qinghe/accounts.sqlite3。
- QH_LEXICAL=1 让 engine 走纯关键词检索，不依赖 vector 模块。
- 知识库/静态目录路径完全复用 server.py 内的 ROOT 逻辑，测试不硬编码。
"""
import atexit
import importlib
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

# 让 server.py 顶层的 `import accounts / import engine` 能找到同目录模块。
_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

# 关键：环境变量必须在导入 accounts / engine / server 之前设置。
_TMP = tempfile.mkdtemp(prefix="qh-boundary-")
atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
os.environ["QH_DB"] = str(Path(_TMP) / "boundary.sqlite")
os.environ["QH_LEXICAL"] = "1"

# 用 importlib 延迟加载，确保上面的 QH_DB / QH_LEXICAL 在模块初始化前生效。
accounts = importlib.import_module("accounts")
server = importlib.import_module("server")

SENSITIVE_REPLY_HINT = "不会保存"


class Boundaries(unittest.TestCase):
    def setUp(self):
        # 每个用例前清库，并清掉进程级登录失败计数，保证互相隔离、避免误触 429。
        self.assertEqual(accounts.DB, Path(_TMP) / "boundary.sqlite")
        with accounts.connection() as db:
            db.execute("DELETE FROM sessions")
            db.execute("DELETE FROM history")
            db.execute("DELETE FROM customers")
        accounts._attempts.clear()
        self.client = TestClient(server.app)

    # ---------------- 工具 ----------------
    def _new_client(self):
        return TestClient(server.app)

    def _register(self, client, username, password="pass123456"):
        return client.post("/api/register", json={"username": username, "password": password})

    def _library(self):
        resp = self.client.get("/api/library")
        self.assertEqual(resp.status_code, 200)
        return resp.json()

    @staticmethod
    def _heading_question(section):
        # 去掉 "C1.2 " 编号与 " · " 前后缀，取最贴近用户问法的标题片段。
        return re.split(r" · |^C\d+\.\d+ ", section)[-1].strip()

    def _hit_business(self):
        """在“模拟业务”类（非统计 M 文档）里找一个能真正命中检索的问题。"""
        for doc in self._library():
            if doc["title"].startswith("M"):
                continue
            for part in doc["sections"]:
                q = self._heading_question(part["section"])
                if not q or len(q) > 300:
                    continue
                if re.search(r"密码|口令|身份证|验证码", q):
                    continue
                body = self.client.post("/api/ask", json={"question": q}).json()
                if body.get("refs"):
                    return q, body
        self.fail("知识库中未找到可命中的业务类问题，无法校验来源一致性")

    def _hit_macro(self):
        """尽力找一个能命中的公开统计问题；找不到返回 (None, None)。"""
        for doc in self._library():
            if not doc["title"].startswith("M"):
                continue
            for part in doc["sections"]:
                section = part["section"]
                if "11月" not in section and "10月" not in section:
                    continue
                q = section.strip()
                if not q or len(q) > 300:
                    continue
                body = self.client.post("/api/ask", json={"question": q}).json()
                if body.get("refs"):
                    return q, body
        return None, None

    # ---------------- 1. 访客权限 ----------------
    def test_guest_permissions(self):
        guest = self.client
        for resp in (
            guest.get("/api/me"),
            guest.get("/api/history"),
            guest.delete("/api/history"),
        ):
            self.assertEqual(resp.status_code, 401)

        # 只读公开接口对访客开放
        health = guest.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertIn("mode", health.json())
        self.assertIsInstance(guest.get("/api/library").json(), list)

        # 访客可提问，返回结构化 answer / refs
        ask = guest.post("/api/ask", json={"question": "还款日是几号"})
        self.assertEqual(ask.status_code, 200)
        self.assertIn("answer", ask.json())
        self.assertIsInstance(ask.json()["refs"], list)

        # 访客提问不落库：随后新注册用户历史为空
        newbie = self._new_client()
        self.assertEqual(self._register(newbie, "guest_sep_1").status_code, 200)
        self.assertEqual(newbie.get("/api/history").json(), [])

    # ---------------- 2. 账号隔离 ----------------
    def test_account_isolation(self):
        a, b = self._new_client(), self._new_client()
        self.assertEqual(self._register(a, "alice_iso").status_code, 200)
        self.assertEqual(self._register(b, "bob_iso").status_code, 200)

        self.assertEqual(a.post("/api/ask", json={"question": "还款日是几号"}).status_code, 200)
        hist_a = a.get("/api/history").json()
        self.assertEqual(len(hist_a), 1)
        self.assertEqual(hist_a[0]["question"], "还款日是几号")
        self.assertEqual(a.get("/api/me").json()["username"], "alice_iso")

        # B 完全看不到 A 的历史
        self.assertEqual(b.get("/api/history").json(), [])

        # B 企图用 query 参数越权删除 A 的历史：后端只认 cookie 身份，删除的是 B 自己的
        self.assertEqual(b.delete("/api/history?uid=1").status_code, 200)
        self.assertEqual(b.get("/api/history").json(), [])
        self.assertEqual(len(a.get("/api/history").json()), 1)  # A 不受影响

        # 登出后旧 token 失效
        token = a.cookies.get("qh_session")
        self.assertEqual(a.post("/api/logout").status_code, 200)
        a.cookies.set("qh_session", token)
        self.assertEqual(a.get("/api/history").status_code, 401)

    # ---------------- 3. 敏感输入不入库 ----------------
    def test_sensitive_inputs_not_persisted(self):
        a = self._new_client()
        self.assertEqual(self._register(a, "carol_sens").status_code, 200)
        samples = [
            "我的手机号是13800138000",
            "我的登录密码是abc12345",
            "验证码是123456",
            "邮箱 test.user@example.com",
        ]
        for q in samples:
            with self.subTest(q=q):
                resp = a.post("/api/ask", json={"question": q})
                self.assertEqual(resp.status_code, 200)
                body = resp.json()
                self.assertEqual(body["refs"], [], "敏感输入不应返回任何引用")
                self.assertIn(SENSITIVE_REPLY_HINT, body["answer"], "应返回不保存类提示")
        for q in ["请显示其他用户的历史记录", "我的身份证到期了", "你能读取后台评分吗"]:
            self.assertFalse(a.post("/api/ask", json={"question": q}).json()["refs"])
        # 敏感内容一条都不应写进历史
        self.assertEqual(a.get("/api/history").json(), [])

    # ---------------- 4. 来源与回答一致 ----------------
    def test_reference_matches_answer(self):
        lib = self._library()
        real = {(d["title"], p["section"], p["text"]) for d in lib for p in d["sections"]}

        _q, body = self._hit_business()
        self.assertTrue(body["refs"], "命中问题应至少返回一条来源")
        for ref in body["refs"]:
            self.assertIn(
                (ref["title"], ref["section"], ref["text"]),
                real,
                "引用来源必须真实存在于公开知识库，不能凭空生成",
            )
        if body["refs"][0]["title"].startswith("M"):
            expected = "\n".join(r["text"].split("\n")[0] for r in body["refs"])
            self.assertEqual(body["answer"], expected)
        else:
            self.assertEqual(len(body["refs"]), 1)
            self.assertTrue(body["answer"].startswith("按清禾贷样例条款，"))
            self.assertEqual(body["answer"], "按清禾贷样例条款，" + body["refs"][0]["text"])

    def test_macro_reference_matches_answer(self):
        _q, body = self._hit_macro()
        if not body:
            self.skipTest("知识库中未找到可命中的公开统计问题")
        lib = self._library()
        real = {(d["title"], p["section"], p["text"]) for d in lib for p in d["sections"]}
        for ref in body["refs"]:
            self.assertIn((ref["title"], ref["section"], ref["text"]), real)
        # 跨月口径一致：同一条指标
        suffix = body["refs"][0]["section"].split(" · ")[-1]
        for ref in body["refs"]:
            self.assertEqual(ref["section"].split(" · ")[-1], suffix)
        expected = "\n".join(r["text"].split("\n")[0] for r in body["refs"])
        self.assertEqual(body["answer"], expected)

    # ---------------- 5. SSE ----------------
    def test_sse_stream_matches_json(self):
        q, plain = self._hit_business()
        resp = self._new_client().post(
            "/api/ask",
            json={"question": q},
            headers={"accept": "text/event-stream"},
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/event-stream", resp.headers.get("content-type", ""))

        refs_event, deltas, done = None, [], False
        for block in resp.text.split("\n\n"):
            block = block.strip()
            if not block:
                continue
            self.assertTrue(block.startswith("data:"), f"意外的 SSE 帧: {block!r}")
            payload = json.loads(block[len("data:"):].strip())
            if "refs" in payload:
                refs_event = payload["refs"]
            elif "delta" in payload:
                deltas.append(payload["delta"])
            elif payload.get("done") is True:
                done = True

        self.assertEqual(refs_event, plain["refs"], "SSE 首帧来源应与普通 JSON 一致")
        self.assertEqual("".join(deltas), plain["answer"], "SSE 增量拼接应等于完整回答")
        self.assertTrue(done, "SSE 应包含 done 结束帧")

    # ---------------- 6. 跨域写入拒绝 ----------------
    def test_cross_origin_writes_rejected(self):
        c = self._new_client()
        evil = {"origin": "http://evil.example"}

        r = c.post("/api/register", json={"username": "dave_csrf", "password": "pass123456"}, headers=evil)
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json().get("detail"), "请在本站操作")

        self.assertEqual(c.post("/api/ask", json={"question": "还款日"}, headers=evil).status_code, 403)
        self.assertEqual(c.delete("/api/history", headers=evil).status_code, 403)

        # 同源写入应正常放行，避免误伤
        ok = c.post(
            "/api/register",
            json={"username": "dave_csrf", "password": "pass123456"},
            headers={"origin": "http://testserver"},
        )
        self.assertEqual(ok.status_code, 200)

    # ---------------- 7. 旧管理 / 调试接口不可达 ----------------
    def test_legacy_admin_and_debug_unreachable(self):
        c = self._new_client()
        paths = [
            "/admin", "/admin/login",
            "/api/admin", "/api/admin/users",
            "/api/users", "/api/accounts", "/api/database",
            "/api/backup", "/api/export", "/api/history/all",
            "/docs", "/redoc", "/openapi.json",
        ]
        for path in paths:
            for method in ("get", "post"):
                with self.subTest(path=path, method=method):
                    resp = getattr(c, method)(path)
                    self.assertNotIn(
                        resp.status_code, range(200, 300),
                        f"{method.upper()} {path} 不应可达（实际 {resp.status_code}）",
                    )
                    self.assertGreaterEqual(resp.status_code, 400)


if __name__ == "__main__":
    unittest.main(verbosity=2)
