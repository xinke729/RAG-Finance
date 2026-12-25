# Bank RAG BFF（银行智能问答后端 · 阶段 01/02）

> 独立 Python 子项目：FastAPI BFF，双轨引擎——**参考轨 RAGFlow**（默认）与**核心轨 `rag_engine/`（自研，开发中）**。
> 演示采用固定账号 `root / 123`；已支持 **B/C 双场景 + 元数据（tenant / doc_type / effective_date）**。

## 功能概览

- 认证（JWT）｜B/C 双场景知识库｜文档上传/解析/分块/重处理/删除同步
- 真实 RAG 问答（混合检索 + 相似度阈值 + 多轮上下文）｜中文精简 + 出处路径 + 引用卡片
- 无证据拒答｜SSE 流式｜RAG 调试｜PWA（手机可加到主屏）
- **引擎开关 `ENGINE_MODE`**：`reference`=RAGFlow（默认）；`core`=自研核心轨（占位，调用返回"开发中"）

## 启动

```bash
cd bank-rag-app/backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
# 创建 backend/.env（参考 .env.example）：RAGFLOW_BASE_URL / RAGFLOW_API_KEY
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8001
```

- 页面：`http://localhost:8001/`　手机：`http://<Mac局域网IP>:8001/`
- API 文档：`http://localhost:8001/docs`　账号：`root / 123`

## 自测

```bash
cd bank-rag-app/backend
BANK_BFF_URL=http://127.0.0.1:8001 .venv/bin/python self_test.py      # 单库全链路（22 项）
BANK_BFF_URL=http://127.0.0.1:8001 .venv/bin/python baseline_test.py  # B/C 双场景基线
```

## 目录与路由导图

```bash
python3 ../docs/03-项目目录与路由中文导图.py
```

## 双轨引擎

| 引擎 | 位置 | 状态 |
|---|---|---|
| 参考轨 | `app/services/ragflow_client.py`（RAGFlow HTTP） | ✅ 可用（默认 `ENGINE_MODE=reference`） |
| 核心轨 | `app/rag_engine/`（ingestion/retrieval/orchestration/tools/evaluation） | 🚧 骨架（`ENGINE_MODE=core` 时返回"开发中"） |

## B/C 双场景与元数据

- 知识库含 `tenant`（C=对外客服 / B=内部合规），`GET /knowledge-bases?tenant=C` 可过滤。
- 文档含 `doc_type`（利率/FAQ/制度/风控…）与 `effective_date`（YYYY-MM-DD，供日后时效过滤）。
- 上传接口支持 `doc_type`、`effective_date` 表单字段。

## 主要接口（前缀 `/api/v1`）

`/auth/login`、`/users/me`、`/knowledge-bases`（支持 tenant）、`/knowledge-bases/{id}/documents`、`/documents/{id}`、`/documents/{id}/chunks`、`/documents/{id}/reprocess`、`/chat/sessions`、`/chat/sessions/{id}/messages`（含 `/stream` 流式）、`/rag/retrieve`、`/rag/debug`。

## 配置（环境变量 / backend/.env）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `ENGINE_MODE` | `reference` | reference / core |
| `DATABASE_URL` | `sqlite:///./bank_rag.db` | 业务库 |
| `JWT_SECRET` | change-me-in-production | JWT 密钥 |
| `ROOT_USERNAME` / `ROOT_PASSWORD` | root / 123 | 演示账号 |
| `RAGFLOW_BASE_URL` | http://localhost:9380 | RAGFlow 地址 |
| `RAGFLOW_API_KEY` | 空 | RAGFlow API Key（必填） |
| `SIMILARITY_THRESHOLD` | 0.15 | 相关性阈值（低于则拒答） |
| `RETRIEVAL_TOP_K` | 5 | 默认召回数 |
| `HISTORY_TURNS` | 6 | 多轮上下文条数 |
| `MAX_UPLOAD_MB` | 50 | 上传上限 |