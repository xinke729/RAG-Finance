"""核心轨（自研）引擎占位实现。

按蓝图在 rag_engine/ 各子包内用 LangChain→LangGraph 拼装可观测、可调参的各级组件。
在实现完成前，任何调用都会抛 NotImplementedError，由 BFF 统一返回"核心轨开发中"提示，
从而保证 ENGINE_MODE 切换可用（reference 正常，core 明确提示未就绪）。
"""


class CoreRagEngine:
    def __init__(self) -> None:
        from app.core.config import settings

        self.mode = settings.engine_mode

    def _not_ready(self, *args, **kwargs):
        raise NotImplementedError(
            "核心轨（自研 LangChain/LangGraph）引擎尚未实现，"
            "请将 ENGINE_MODE 设为 reference 使用 RAGFlow 参考轨。"
        )

    def retrieve(self, *args, **kwargs):  # noqa: D401
        self._not_ready()

    def chat(self, *args, **kwargs):
        self._not_ready()