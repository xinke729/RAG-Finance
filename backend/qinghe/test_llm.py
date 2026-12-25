"""可选的 DeepSeek 润色的单元测试。

全部使用 unittest + unittest.mock，绝不发起真实外网请求：
- 未配置 Key：llm_enabled=False，问答与 engine.ask 原文完全一致。
- Mock 正常返回：JSON 与 SSE 均输出润色回答，且 refs 与命中原文完全一致。
- Mock 超时 / 500：自动无感降级为本地原文回答，返回 200 且不崩溃。

运行方式（与本文件同目录）：
    .venv/bin/python -m unittest -v test_llm.py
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
from unittest import mock

import httpx
from fastapi.testclient import TestClient

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

# 与 test_accounts / test_boundaries 一致：走纯关键词检索，不依赖向量模型与外网。
os.environ.setdefault("QH_LEXICAL", "1")
if "QH_DB" not in os.environ:
    _TMP = tempfile.mkdtemp(prefix="qh-llm-")
    atexit.register(lambda: shutil.rmtree(_TMP, ignore_errors=True))
    os.environ["QH_DB"] = str(Path(_TMP) / "llm.sqlite")

# 测试绝不应使用真实密钥；清掉外部环境可能存在的值，避免误触发外网。
os.environ.pop("DEEPSEEK_API_KEY", None)

import engine  # noqa: E402
accounts = importlib.import_module("accounts")
server = importlib.import_module("server")
llm = importlib.import_module("llm")


class LLM(unittest.TestCase):
    def setUp(self):
        os.environ.pop("DEEPSEEK_API_KEY", None)
        with accounts.connection() as db:
            db.execute("DELETE FROM sessions")
            db.execute("DELETE FROM history")
            db.execute("DELETE FROM customers")
        accounts._attempts.clear()
        self.client = TestClient(server.app)

    # ---------------- 工具 ----------------
    def _find_hit(self):
        """在业务类知识里找一个 engine.ask 能命中 refs 的问题，返回 (问题, 原文结果)。"""
        for doc in server.library:
            if doc["title"].startswith("M"):
                continue
            for part in doc["sections"]:
                q = re.split(r" · |^C\d+\.\d+ ", part["section"])[-1].strip()
                if not q or len(q) > 300:
                    continue
                if re.search(r"密码|口令|身份证|验证码", q):
                    continue
                result = engine.ask(q, server.library)
                if result["refs"]:
                    return q, result
        self.fail("知识库中未找到可命中的业务类问题，无法验证润色与降级")

    @staticmethod
    def _fake_client(content=None, lines=None, post_exc=None, raise_exc=None):
        """构造一个可同时服务同步 post 与流式 stream 的假 httpx 客户端。"""
        mock_client = mock.MagicMock()
        inner = mock.MagicMock()
        mock_client.__enter__.return_value = inner
        mock_client.__exit__.return_value = False

        response = mock.MagicMock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"choices": [{"message": {"content": content}}]}
        if lines is not None:
            response.iter_lines.return_value = lines
        if raise_exc is not None:
            response.raise_for_status.side_effect = raise_exc

        if post_exc is not None:
            inner.post.side_effect = post_exc
            inner.stream.side_effect = post_exc
        else:
            inner.post.return_value = response
            stream_ctx = mock.MagicMock()
            stream_ctx.__enter__.return_value = response
            stream_ctx.__exit__.return_value = False
            inner.stream.return_value = stream_ctx
        return mock_client

    @staticmethod
    def _parse_sse(text):
        refs_event, deltas, done = None, [], False
        for block in text.split("\n\n"):
            block = block.strip()
            if not block:
                continue
            if not block.startswith("data:"):
                raise AssertionError(f"意外的 SSE 帧: {block!r}")
            payload = json.loads(block[len("data:"):].strip())
            if "refs" in payload:
                refs_event = payload["refs"]
            elif "delta" in payload:
                deltas.append(payload["delta"])
            elif payload.get("done") is True:
                done = True
        return refs_event, deltas, done

    # ---------------- 1. 未配置 Key ----------------
    def test_disabled_without_key(self):
        os.environ.pop("DEEPSEEK_API_KEY", None)
        health = self.client.get("/api/health").json()
        self.assertIs(health["llm_enabled"], False)

        q, plain = self._find_hit()
        body = self.client.post("/api/ask", json={"question": q}).json()
        self.assertEqual(body["answer"], plain["answer"])
        self.assertEqual(body["refs"], plain["refs"])

    # ---------------- 2. Mock 正常返回：JSON + SSE ----------------
    def test_polished_json_and_sse(self):
        q, plain = self._find_hit()
        expected_refs = plain["refs"]
        fake = self._fake_client(
            content="润色后的回答",
            lines=[
                'data: {"choices":[{"delta":{"content":"润色"}}]}',
                'data: {"choices":[{"delta":{"content":"后的回答"}}]}',
                'data: [DONE]',
            ],
        )
        with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-test"}):
            with mock.patch.object(llm, "_new_client", return_value=fake):
                self.assertIs(llm.is_enabled(), True)

                # JSON：润色回答 + refs 一致
                body = self.client.post("/api/ask", json={"question": q}).json()
                self.assertEqual(body["answer"], "润色后的回答")
                self.assertEqual(body["refs"], expected_refs)

                # SSE：首帧 refs 一致，delta 拼接为润色回答，含 done 帧
                resp = self.client.post(
                    "/api/ask",
                    json={"question": q},
                    headers={"accept": "text/event-stream"},
                )
                self.assertEqual(resp.status_code, 200)
                refs_event, deltas, done = self._parse_sse(resp.text)
                self.assertEqual(refs_event, expected_refs)
                self.assertEqual("".join(deltas), "润色后的回答")
                self.assertTrue(done)

    # ---------------- 3. Mock 超时 / 500：无感降级 ----------------
    def test_fallback_on_timeout_and_500(self):
        q, plain = self._find_hit()
        expected_answer, expected_refs = plain["answer"], plain["refs"]

        request = httpx.Request("POST", "https://api.deepseek.com/v1/chat/completions")
        err500 = httpx.HTTPStatusError(
            "500 server error",
            request=request,
            response=httpx.Response(500, request=request),
        )
        cases = [
            ("timeout", dict(post_exc=httpx.TimeoutException("timeout"))),
            ("server_error", dict(raise_exc=err500)),
        ]
        for name, kwargs in cases:
            with self.subTest(case=name):
                fake = self._fake_client(**kwargs)
                with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-test"}):
                    with mock.patch.object(llm, "_new_client", return_value=fake):
                        # JSON：200 且等于本地原文
                        body = self.client.post("/api/ask", json={"question": q}).json()
                        self.assertEqual(body["answer"], expected_answer)
                        self.assertEqual(body["refs"], expected_refs)

                        # SSE：200 且增量拼接等于本地原文
                        resp = self.client.post(
                            "/api/ask",
                            json={"question": q},
                            headers={"accept": "text/event-stream"},
                        )
                        self.assertEqual(resp.status_code, 200)
                        refs_event, deltas, done = self._parse_sse(resp.text)
                        self.assertEqual(refs_event, expected_refs)
                        self.assertEqual("".join(deltas), expected_answer)
                        self.assertTrue(done)


if __name__ == "__main__":
    unittest.main(verbosity=2)
