"""Read-only public knowledge, private account history. Run from this directory."""
import json
import re
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

import accounts
import engine
import llm

ROOT = Path(__file__).resolve().parents[2]
library = engine.load(ROOT / 'docs/04-清禾消费贷/知识库')
if not library:
    raise RuntimeError("未发现已发布知识库")
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"])
app.include_router(accounts.router)


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method in ("POST", "DELETE"):
        origin = request.headers.get("origin")
        if origin and origin != str(request.base_url).rstrip("/"):
            return JSONResponse({"detail": "请在本站操作"}, 403)
        if request.method == "POST":
            length = request.headers.get("content-length", "")
            if not length.isdigit() or len(length) > 5 or int(length) > 4096:
                return JSONResponse({"detail": "请求过长"}, 413)
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    return response


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "请检查输入格式，问题长度为 1 至 300 字"}, 422)


@app.get("/api/health")
def health():
    return dict(mode=engine.MODE, documents=len(library),
                sections=sum(len(d["sections"]) for d in library),
                llm_enabled=llm.is_enabled())


@app.get("/api/library")
def documents():
    return library


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    question: str = Field(min_length=1, max_length=300)


@app.post("/api/ask")
def ask(body: Question, request: Request, uid: int | None = Depends(accounts.optional)):
    question = body.question
    sensitive = bool(re.search(r"(?:\d[ -]?){7,}|[\w.-]+@[\w.-]+|密码|口令|验证码.{0,6}\d", question))
    chat_mode = False
    if sensitive:
        result = {"answer": "请去掉个人号码、密码或验证码后再提问。此条咨询不会保存。", "refs": []}
    else:
        result = engine.ask(question, library)
        if not result["refs"] and llm.is_chitchat(question):
            chat_mode = True
            result = {"answer": llm.chat_fallback(question), "refs": []}
        elif uid is not None and result['refs']:
            accounts.save(uid, question, **result)

    # 命中 refs 或礼貌寒暄/身份介绍时，若已配置 DeepSeek 则走流式模型生成；超范围/越权保持严格拒答。
    use_llm = (bool(result["refs"]) or chat_mode) and llm.is_enabled()

    if "text/event-stream" not in request.headers.get("accept", ""):
        if use_llm:
            answer = llm.generate(question, result["refs"], result["answer"], chat_mode=chat_mode)
            return {"answer": answer, "refs": result["refs"]}
        return result

    def events():
        yield "data: " + json.dumps({"refs": result["refs"]}, ensure_ascii=False) + "\n\n"
        if use_llm:
            try:
                for piece in llm.stream(question, result["refs"], result["answer"], chat_mode=chat_mode):
                    if piece:
                        yield "data: " + json.dumps({"delta": piece}, ensure_ascii=False) + "\n\n"
            except Exception:
                # 极端兜底：llm.stream 已在内部降级，这里再保底补发原文。
                yield "data: " + json.dumps({"delta": result["answer"]}, ensure_ascii=False) + "\n\n"
        else:
            for i in range(0, len(result["answer"]), 24):
                yield "data: " + json.dumps({"delta": result["answer"][i:i+24]}, ensure_ascii=False) + "\n\n"
        yield 'data: {"done":true}\n\n'

    return StreamingResponse(events(), media_type="text/event-stream")


app.mount("/", StaticFiles(directory=ROOT / "frontend/qinghe", html=True))
