# rag_engine/ · 自研核心轨（LangChain → LangGraph）插槽

> 与 `services/ragflow_client.py`（参考轨 / RAGFlow）并列。通过 `ENGINE_MODE` 切换：
> `reference`（默认，走 RAGFlow） / `core`（走本引擎，当前为占位，未实现前调用会明确报错）。

## 目录与蓝图阶段对应

| 子包 | 职责 | 对应蓝图阶段 |
|---|---|---|
| `ingestion/` | PaddleOCR-VL 解析、Markdown 清洗、**父子分块** | 阶段 03 |
| `retrieval/` | **BM25 + BGE-M3 + RRF** 混合召回、BGE-Reranker 精排 | 阶段 04 / 06 |
| `orchestration/` | **85 分意图分流 + HyDE + LangGraph** 反问澄清 / CRAG 自检 | 阶段 05 / 07 |
| `tools/` | 月供计算器、模拟账单查询等 Tool Calling | 阶段 07 |
| `evaluation/` | **RAGAS** 四大指标自动化评测 + 黄金测试集 | 阶段 09 |

## 当前状态

- 骨架已建，`core_engine.py` 为占位实现（调用抛 `NotImplementedError`）。
- BFF 在 `chat` / `rag` 接口的 `_resolve_kb` 处检测 `engine_mode=="core"` 并返回 501 提示，保证切换可控、不误用参考轨。
- 实现顺序建议：先 `ingestion` + `retrieval` 打通"父子分块 + BM25/BGE-M3 混合检索"，再 `orchestration` 引入分流/HyDE/LangGraph，最后 `evaluation` 用 RAGAS 闭环调优。