"""自研核心轨 RAG 引擎（LangChain → LangGraph）插槽。

当前仅搭骨架；具体实现按蓝图阶段 03–09 逐步填充：
    ingestion/      PaddleOCR-VL 解析 + 父子分块
    retrieval/      BM25 + BGE-M3 + RRF 混合召回
    orchestration/  85 分意图分流 + HyDE + LangGraph 反问/自检
    tools/          月供计算器 / 模拟账单等 Tool Calling
    evaluation/     RAGAS 自动化评测

切换引擎：环境变量 ENGINE_MODE=core（默认 reference，走 RAGFlow 参考轨）。
"""

from app.rag_engine.core_engine import CoreRagEngine  # noqa: F401