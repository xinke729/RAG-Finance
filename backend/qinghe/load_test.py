"""Local SSE integration load. Only run on a disposable instance at port 18765."""
import argparse
from contextlib import AsyncExitStack
import asyncio
import json
import time
import subprocess
from secrets import token_hex
import httpx


questions = ["提前还款要手续费吗？","结清证明","每个月几号还钱？","银行卡丢失怎么办？","10月的M2是多少","扣款查询"]
parser = argparse.ArgumentParser()
parser.add_argument("pid", type=int)
parser.add_argument("--profile", choices=("burst","steps","soak"), default="burst")
parser.add_argument("--port", type=int, choices=(18765,18766), default=18765)
args = parser.parse_args()


async def run():
    if args.profile == "soak":
        levels = [(10, 1800)]
    else:
        levels = [(i,300 if args.profile == "steps" else 15) for i in (1,5,10,20)]
    async with AsyncExitStack() as stack:
        clients = []
        for i in range(max(n for n,seconds in levels)):
            session = await stack.enter_async_context(httpx.AsyncClient(
                base_url=f"http://127.0.0.1:{args.port}", timeout=12, trust_env=False))
            (await session.post("/api/register", json={"username":"load"+token_hex(5),
                                                        "password":token_hex(12)})).raise_for_status()
            clients.append(session)
        for level, duration in levels:
            first, elapsed, errors, memory = [], [], [], []
            start = time.monotonic()
            async def monitor():
                while time.monotonic()-start < duration:
                    rss = subprocess.check_output(["ps","-o","rss=","-p",str(args.pid)])
                    memory.append(int(rss)*1024/1e6)
                    await asyncio.sleep(.5)

            async def worker(i):
                client = clients[i]
                while time.monotonic()-start < duration:
                    t = time.monotonic()
                    try:
                        async with client.stream("POST","/api/ask",json={"question":questions[i%len(questions)]},
                                                 headers={"Accept":"text/event-stream"}) as r:
                            r.raise_for_status()
                            ttft = None
                            done = False
                            async for line in r.aiter_lines():
                                if not line.startswith("data: "):
                                    continue
                                event = json.loads(line[6:])
                                if event.get("delta") and ttft is None:
                                    ttft = (time.monotonic()-t)*1000
                                done |= bool(event.get("done"))
                            assert done and ttft is not None
                            first.append(ttft)
                            elapsed.append((time.monotonic()-t)*1000)
                    except Exception as exc:
                        errors.append(type(exc).__name__)
                    i+=1
                    if args.profile != "burst":
                        await asyncio.sleep(max(0,1-(time.monotonic()-t)))
            await asyncio.gather(monitor(),*(worker(i) for i in range(level)))
            def pct(values, percentage):
                return round(sorted(values)[int(len(values)*percentage/100)],2) if values else None
            print(json.dumps(dict(concurrency=level, seconds=duration, requests=len(elapsed)+len(errors),
                errors=len(errors), rps=round(len(elapsed)/(time.monotonic()-start),2),
                first_p95=pct(first,95), ms=[pct(elapsed,p) for p in (50,95,99)],
                rss_MB=round(max(memory),2))), flush=True)

asyncio.run(run())
