# 清禾银行 RAG 陪跑示例 · 后端（qinghe）

一个本地优先的消费贷公开业务问答演示：以关键词/向量检索命中的**公开原文**作答，
可选接入 DeepSeek 做润色，任何异常都自动降级为原文，保证零报错、引用与回答一致。

## 系统架构

| 模块 | 职责 |
| --- | --- |
| `server.py` | FastAPI 单进程服务：托管静态前端与 `/api/*` 接口；内置 TrustedHost、同源写保护、安全响应头与输入校验。`/api/ask` 支持 JSON 与 SSE 流式。 |
| `engine.py` | 本地只读知识库检索与作答。仅以命中的公开原文回答；命中不到即拒答，不改写原文。 |
| `vector.py` | 量化 BGE 向量检索（可选）。设置 `QH_LEXICAL=1` 时关闭向量，仅走关键词。 |
| `accounts.py` | 本地 SQLite 客户账号、会话与咨询历史。密码 scrypt 加盐哈希；命中敏感信息的问题不落库。 |
| `llm.py` | 可选 DeepSeek 润色。仅把本次命中并展示在前端的 `refs` 原文作为唯一依据；未配置密钥、`refs` 为空、超时或异常时，自动降级为 `engine.ask()` 原文。 |

数据流：`/api/ask` → `engine.ask()` 得到 `{answer, refs}` →（登录且命中则落库）→
若命中 `refs` 且 `llm.is_enabled()`，JSON 用 `llm.generate()` 润色、SSE 用 `llm.stream()`
先发 `{"refs": ...}` 再逐段 `{"delta": ...}`，异常自动降级原文，最后 `{"done": true}`。

## 一键启动

```bash
./start.command
```

- 首次运行会用 `uv` 创建 `.venv` 并安装 `requirements.txt`，默认监听 `http://127.0.0.1:8765`。
- 纯关键词模式（不下载向量模型）：`QH_LEXICAL=1 ./start.command`
- 自定义端口：`QH_PORT=9000 ./start.command`

## 可选接入 DeepSeek

不配置时 `llm_enabled=false`，问答只返回本地原文，功能完全可用。

```bash
export DEEPSEEK_API_KEY=sk-xxxx                       # 必填，缺失则自动禁用润色
export DEEPSEEK_BASE_URL=https://api.deepseek.com/v1  # 可选，默认即此值
export DEEPSEEK_MODEL=deepseek-chat                   # 可选，默认即此值
export DEEPSEEK_TIMEOUT=8                             # 可选，单位秒，默认 8
./start.command
```

`/api/health` 会返回 `llm_enabled` 布尔值用于前端/巡检判断，**绝不泄露密钥**。

## API 列表

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查：`mode`、`documents`、`sections`、`llm_enabled` |
| GET | `/api/library` | 公开知识库全文 |
| POST | `/api/ask` | 提问；`Accept: text/event-stream` 时走 SSE 流式 |
| POST | `/api/register` | 注册并自动登录 |
| POST | `/api/login` | 登录 |
| POST | `/api/logout` | 退出登录 |
| GET | `/api/me` | 当前登录用户 |
| GET | `/api/history` | 咨询历史（需登录） |
| DELETE | `/api/history` | 清空咨询历史（需登录） |

## 单元测试

```bash
.venv/bin/python -m unittest -v test_accounts.py test_boundaries.py test_llm.py
```

`test_llm.py` 全部使用 `unittest.mock`，不发起真实外网请求，覆盖：
未配置 Key 时原文一致、Mock 正常返回时 JSON/SSE 润色且 `refs` 一致、Mock 超时与 500 时无感降级。

## RAGAS 与压测

```bash
.venv/bin/python evaluate.py            # 生成 results.json 检索结果（离线，无外网）
.venv/bin/python score_ragas.py         # RAGAS 离线评估 recall_at_5 / precision_at_1
.venv/bin/python eval_local.py <知识库目录>   # 本地检索 Top1 / Top5 / P95 时延

# 压测需在一次性实例（端口 18765）上进行：
.venv/bin/python load_test.py <pid> --profile burst --port 18765
```

> RAGAS 相关脚本依赖 `ragas==0.3.9`（未列入基础 `requirements.txt`，按需单独安装）。
