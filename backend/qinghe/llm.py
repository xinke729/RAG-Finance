"""可选的 DeepSeek 接入：仅在配置密钥且命中资料时，用资料原文润色回答。

设计原则：本次命中并展示在前端的 refs 原文是唯一依据；任何缺失配置、空资料、
请求超时或返回异常都静默降级为 engine.ask() 的原文答案，保证零报错、引用与回答
严格一致。仅使用已安装的 httpx，不新增第三方依赖。
"""
import json
import os
import re
from pathlib import Path

import httpx

DEFAULT_BASE_URL = "https://api.deepseek.com/v1"
DEFAULT_MODEL = "deepseek-chat"
DEFAULT_TIMEOUT = 8.0
ENV_FILE = Path(__file__).with_name(".env")

SYSTEM_PROMPT = (
    "你是清禾银行的公开业务问答助手。"
    "只根据提供资料简洁准确作答，不得编造数字、条款或操作步骤。"
    "若资料未覆盖所问内容，请直接说明资料未覆盖，不要臆测或补充资料以外的常识。"
)

CHAT_SYSTEM_PROMPT = (
    "你是「清禾银行 · 智能消费贷客服助手」，底层由 DeepSeek 大模型驱动，并结合本地混合检索（RAG）知识库提供服务。"
    "请用自然、友好、简洁的银行专业客服语气回应用户的问候、致谢或身份/模型/功能咨询。"
    "当用户询问你是什么模型或你是谁时，请明确回答你是由 DeepSeek 大模型驱动的清禾银行智能消费贷客服助手。"
    "同时可简要提示用户可直接咨询：提前还款、还款计划、扣款异常、签约换卡、结清证明、利率费用，以及 2026 年 10 月和 11 月公开金融统计数据。"
    "注意：不办理实际资金交易，也不编造任何具体业务政策或数据。"
)

_CHITCHAT_RE = re.compile(
    r"^(?:"
    r"(?:你|您)好[呀啊吗嘛呢!！~。.,，\s]*"
    r"|(?:嗨|哈喽|hello|hi|hey|在吗|有人吗|早上好|上午好|中午好|下午好|晚上好)[呀啊吗嘛呢!！~。.,，\s]*"
    r"|(?:谢谢|多谢|感谢|辛苦了|再见|拜拜|好的谢谢)[呀啊啦了!！~。.,，\s]*"
    r"|.*(?:你是谁|你叫什么|你是什么(?:模型|ai|助手|系统)|你用的?什么模型|你是哪个模型|什么大模型|模型是什么|介绍一下你自己|自我介绍|你能(?:做|干|帮我做)什么|你会什么|有什么功能|怎么使用|怎么用你)"
    r")$",
    re.IGNORECASE,
)


def is_chitchat(question: str) -> bool:
    """判断是否为礼貌寒暄或助手身份/模型/功能介绍类短句（绝不放行越权或敏感请求）。"""
    q = (question or "").strip()
    if not q or len(q) > 36:
        return False
    return bool(_CHITCHAT_RE.match(q))


def chat_fallback(question: str) -> str:
    """无模型或降级时的友好寒暄与身份说明。"""
    q = (question or "").strip()
    if re.search(r"模型|是谁|叫什么|ai|介绍", q, re.IGNORECASE):
        return (
            "您好！我是清禾银行智能消费贷客服助手，底层接入 DeepSeek 大模型并结合本地混合检索（RAG）知识库提供服务。"
            "您可以直接向我咨询提前还款、还款计划、扣款查询、换卡、结清证明、利率费用，或查询 2026 年 10 月和 11 月公开金融统计数据。"
        )
    if re.search(r"谢谢|感谢|辛苦", q):
        return "不客气！如还有消费贷还款、账单或金融统计方面的问题，随时告诉我。"
    if re.search(r"再见|拜拜", q):
        return "再见！祝您生活愉快，有需要随时回来咨询。"
    return (
        "您好！欢迎来到清禾银行智能消费贷客服。我可以帮您解答提前还款、还款计划、扣款查询、"
        "签约换卡、结清证明、利率费用说明，以及 2026 年 10 月和 11 月公开金融统计数据，请问有什么可以帮您？"
    )


def _load_dotenv() -> dict[str, str]:
    """读取同目录 .env 文件（若存在），优先级高于失效的系统环境变量，且热更新生效。"""
    if os.getenv("QH_LEXICAL") == "1" or os.getenv("QH_DISABLE_DOTENV") == "1":
        return {}
    values: dict[str, str] = {}
    if not ENV_FILE.is_file():
        return values
    try:
        for raw in ENV_FILE.read_text(encoding="utf8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            k = k.strip()
            v = v.strip().strip('"').strip("'")
            if k and v:
                values[k] = v
    except OSError:
        return {}
    return values


def _settings():
    """每次读取配置（.env 优先于系统环境变量），便于热更新且绝不记录或返回密钥。"""
    dot = _load_dotenv()
    get = lambda name, default="": (dot.get(name) or os.getenv(name) or default).strip()
    key = get("DEEPSEEK_API_KEY")
    base = get("DEEPSEEK_BASE_URL", DEFAULT_BASE_URL).rstrip("/")
    model = get("DEEPSEEK_MODEL", DEFAULT_MODEL)
    try:
        timeout = float(get("DEEPSEEK_TIMEOUT") or DEFAULT_TIMEOUT)
    except (TypeError, ValueError):
        timeout = DEFAULT_TIMEOUT
    if timeout <= 0:
        timeout = DEFAULT_TIMEOUT
    return key, base, model, timeout


def is_enabled() -> bool:
    """是否具备调用 DeepSeek 的最低配置（仅判断是否配置了 API Key）。"""
    return bool(_settings()[0])


def _new_client(timeout):
    """独立客户端工厂，便于测试替换；不影响 fastapi/httpx 其它客户端。"""
    return httpx.Client(timeout=timeout)


def _context(refs):
    """把本次命中并展示在前端的 refs 原文拼成唯一依据。"""
    blocks = []
    for index, ref in enumerate(refs, 1):
        title = str(ref.get("title") or "").strip()
        section = str(ref.get("section") or "").strip()
        text = str(ref.get("text") or "").strip()
        blocks.append(f"[资料{index}] 文档：{title}｜章节：{section}\n{text}")
    return "\n\n".join(blocks)


def _messages(question, refs):
    user = (
        "【用户提供的资料】\n"
        f"{_context(refs)}\n\n"
        "【用户问题】\n"
        f"{question.strip()}\n\n"
        "请严格只依据上述资料作答。"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def _prepare(question, refs, stream, chat_mode=False):
    key, base, model, timeout = _settings()
    url = base + "/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    if chat_mode:
        messages = [
            {"role": "system", "content": CHAT_SYSTEM_PROMPT},
            {"role": "user", "content": question.strip()},
        ]
    else:
        messages = _messages(question, refs)
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.4 if chat_mode else 0.2,
        "stream": stream,
    }
    return url, headers, payload, timeout


def generate(question, refs, fallback, chat_mode=False):
    """同步生成润色或寒暄回答；任何异常或空结果都返回 fallback。"""
    if not is_enabled() or (not chat_mode and not refs):
        return fallback
    try:
        url, headers, payload, timeout = _prepare(question, refs, False, chat_mode=chat_mode)
        with _new_client(timeout) as client:
            response = client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
        content = (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        content = (content or "").strip()
        return content or fallback
    except Exception:
        return fallback


def stream(question, refs, fallback, chat_mode=False):
    """流式产出 delta；任何异常都静默降级，不向调用方抛出。

    - 尚未产出任何内容即失败：直接产出 fallback，拼接结果与原文/默认问候一致。
    - 已产出部分内容后失败：补一句降级说明，避免拼接出与资料不符的内容。
    """
    if not is_enabled() or (not chat_mode and not refs):
        yield fallback
        return
    produced = False
    try:
        url, headers, payload, timeout = _prepare(question, refs, True, chat_mode=chat_mode)
        with _new_client(timeout) as client:
            with client.stream("POST", url, headers=headers, json=payload) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line:
                        continue
                    line = line.strip()
                    if not line.startswith("data:"):
                        continue
                    chunk = line[len("data:"):].strip()
                    if chunk == "[DONE]":
                        break
                    try:
                        obj = json.loads(chunk)
                    except json.JSONDecodeError:
                        continue
                    delta = (obj.get("choices") or [{}])[0].get("delta", {}).get("content", "")
                    if delta:
                        produced = True
                        yield delta
    except Exception:
        if not produced:
            yield fallback
        else:
            yield "\n\n（智能润色中断，以上内容依据资料原文。）"
