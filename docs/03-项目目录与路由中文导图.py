#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""03-项目目录与路由中文导图（可直接运行：python3 03-项目目录与路由中文导图.py）

速查 bank-rag-app 的目录结构与 /api/v1 路由，帮助快速理解工程骨架。
"""

TREE = r"""
bank-rag-app/                        你的独立产品根目录（Web/APP/后端/文档/语料）
├── frontend/                        前端（暖感 AI 助手「小暖」单页 + PWA manifest）
├── sample-docs/                     语料库
│   ├── C-对外/                        C 端对外客服语料（存款/信用卡/FAQ）
│   ├── B-内部/                        B 端内部合规语料（信贷审批/风控红线）
│   └── 冲突测试/                      新旧利率公告（时效冲突样本）
├── data/                            本地持久化（SQLite / 上传文件，已 gitignore）
├── docs/                            蓝图与契约文档中心
│   ├── 01-银行RAG系统-从1到99架构与学习蓝图.md
│   ├── 02-银行RAG系统-全景交互蓝图.html
│   ├── 03-项目目录与路由中文导图.py    （本文件）
│   └── api-contract.yaml
├── backend/                         FastAPI 后端工程
│   ├── app/
│   │   ├── main.py                  入口：启动/建表/轻量迁移/静态托管/健康检查
│   │   ├── core/                    config(含 ENGINE_MODE)/security(JWT)
│   │   ├── db/                      session(SQLAlchemy/SQLite)
│   │   ├── models/                  knowledge_base(+tenant)/document(+doc_type,effective_date)/chat
│   │   ├── schemas/                  Pydantic 契约
│   │   ├── api/v1/                  auth / knowledge_bases / documents / chat / rag / router
│   │   ├── services/                ragflow_client(参考轨) / citations(引用溯源)
│   │   └── rag_engine/  [核心轨]     ingestion / retrieval / orchestration / tools / evaluation
│   ├── self_test.py                 单库全链路自测
│   ├── baseline_test.py             B/C 双场景基线自测
│   └── requirements.txt
├── Dockerfile / docker-compose.yml   容器化
└── README.md
"""

ROUTES = [
    ("GET", "/health", "健康检查（含 engine_mode）"),
    ("POST", "/api/v1/auth/login", "登录 root/123"),
    ("POST", "/api/v1/auth/logout", "退出"),
    ("GET", "/api/v1/users/me", "当前用户"),
    ("GET", "/api/v1/knowledge-bases", "知识库列表（支持 ?tenant=C/B 过滤）"),
    ("POST", "/api/v1/knowledge-bases", "创建知识库（可指定 tenant）"),
    ("GET", "/api/v1/knowledge-bases/{id}", "知识库详情"),
    ("DELETE", "/api/v1/knowledge-bases/{id}", "删除知识库"),
    ("GET", "/api/v1/knowledge-bases/{id}/documents", "文档列表"),
    ("POST", "/api/v1/knowledge-bases/{id}/documents", "上传文档（可带 doc_type/effective_date）"),
    ("GET", "/api/v1/documents/{id}", "文档详情"),
    ("DELETE", "/api/v1/documents/{id}", "删除文档（同步 RAGFlow）"),
    ("GET", "/api/v1/documents/{id}/chunks", "分块预览"),
    ("POST", "/api/v1/documents/{id}/reprocess", "重新解析"),
    ("GET", "/api/v1/chat/sessions", "会话列表"),
    ("POST", "/api/v1/chat/sessions", "新建会话"),
    ("GET", "/api/v1/chat/sessions/{id}/messages", "消息历史（含引用）"),
    ("POST", "/api/v1/chat/sessions/{id}/messages", "提问（答案+引用+出处路径）"),
    ("POST", "/api/v1/chat/sessions/{id}/messages/stream", "提问（SSE 流式）"),
    ("DELETE", "/api/v1/chat/sessions/{id}", "删除会话"),
    ("POST", "/api/v1/rag/retrieve", "仅检索（阈值/相似度/出处）"),
    ("POST", "/api/v1/rag/debug", "RAG 调试（召回/重排/耗时）"),
    ("GET", "/api/v1/rag/debug/{trace_id}", "查询调试 trace"),
]


def main() -> None:
    print("=" * 78)
    print(" bank-rag-app · 项目目录中文导图")
    print("=" * 78)
    print(TREE)
    print("=" * 78)
    print(" /api/v1 路由一览")
    print("=" * 78)
    for method, path, desc in ROUTES:
        print("  %-6s %-48s %s" % (method, path, desc))
    print("\n提示：ENGINE_MODE=reference 走 RAGFlow 参考轨；core 为自研核心轨（开发中）。")


if __name__ == "__main__":
    main()
