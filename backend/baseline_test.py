"""B/C 双场景基线自测（阶段 02，参考轨 RAGFlow）。

用法：
    cd bank-rag-app/backend
    BANK_BFF_URL=http://127.0.0.1:8001 .venv/bin/python baseline_test.py

验证：C 端(对外) 与 B 端(内部) 两套知识库分别建库入库、各自问答正确、跨库隔离、
元数据(doc_type/effective_date)落库、无答案拒答，最后自动清理。
"""
import os
import sys
import time

import httpx

BASE = os.environ.get("BANK_BFF_URL", "http://127.0.0.1:8001")
RAGFLOW = os.environ.get("RAGFLOW_BASE_URL", "http://localhost:9380")
DOCS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sample-docs")

C_DOCS = [("C-对外/个人存款业务.md", "利率", "2026-01-01"), ("C-对外/常见问题FAQ.md", "FAQ", "")]
B_DOCS = [("B-内部/信贷审批制度.md", "制度", ""), ("B-内部/风控红线与合规.md", "风控", "")]

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS" if ok else "FAIL"), "-", name, ("| " + detail if detail else ""))


def finish():
    total = len(results)
    passed = sum(1 for _, ok, _ in results if ok)
    print("\n===== B/C 基线自测汇总: %d/%d 通过 =====" % (passed, total))
    sys.exit(0 if passed == total else 1)


def load_key():
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            s = line.strip()
            if s.startswith("RAGFLOW_API_KEY="):
                return s.split("=", 1)[1].strip()
    return os.environ.get("RAGFLOW_API_KEY", "")


def upload(c, H, kb_id, rel, doc_type, eff):
    path = os.path.join(DOCS, rel)
    with open(path, "rb") as f:
        content = f.read()
    r = c.post(
        "/api/v1/knowledge-bases/%s/documents" % kb_id,
        headers=H,
        files={"file": (os.path.basename(rel), content, "text/markdown")},
        data={"doc_type": doc_type, "effective_date": eff},
    )
    return r.json().get("id") if r.status_code == 201 else None


def wait_ready(c, H, did):
    for _ in range(40):
        rr = c.get("/api/v1/documents/%s/chunks" % did, headers=H)
        if rr.status_code == 200 and rr.json():
            return len(rr.json())
        time.sleep(3)
    return 0


def ask(c, H, sid, kb_id, q):
    r = c.post(
        "/api/v1/chat/sessions/%s/messages" % sid,
        headers=H,
        json={"question": q, "kb_id": kb_id, "top_k": 5},
    )
    if r.status_code != 200:
        return "", []
    d = r.json()
    return d.get("message", {}).get("content", ""), d.get("references", [])


def main():
    c = httpx.Client(base_url=BASE, timeout=180)
    tok = c.post("/api/v1/auth/login", json={"username": "root", "password": "123"}).json().get("access_token")
    H = {"Authorization": "Bearer " + tok}
    ts = time.strftime("%H%M%S")

    # 建 C / B 两个知识库
    kc = c.post("/api/v1/knowledge-bases", headers=H, json={"name": "C端-对外客服库_" + ts, "tenant": "C"})
    kb = c.post("/api/v1/knowledge-bases", headers=H, json={"name": "B端-内部合规库_" + ts, "tenant": "B"})
    ok = kc.status_code == 201 and kb.status_code == 201
    check("创建 C/B 两个知识库", ok, "C=%s B=%s" % (kc.status_code, kb.status_code))
    if not ok:
        finish()
    CK, BK = kc.json(), kb.json()
    CKB, BKB = CK["id"], BK["id"]
    check("知识库带租户标记", CK.get("tenant") == "C" and BK.get("tenant") == "B", "C.tenant=%s B.tenant=%s" % (CK.get("tenant"), BK.get("tenant")))

    # 上传
    cids = [upload(c, H, CKB, rel, dt, eff) for rel, dt, eff in C_DOCS]
    bids = [upload(c, H, BKB, rel, dt, eff) for rel, dt, eff in B_DOCS]
    check("C端语料上传", all(cids), "docs=%s" % cids)
    check("B端语料上传", all(bids), "docs=%s" % bids)

    # 等待解析
    cch = [wait_ready(c, H, d) for d in cids if d]
    bch = [wait_ready(c, H, d) for d in bids if d]
    check("C端解析出分块", all(x > 0 for x in cch) and len(cch) > 0, "chunks=%s" % cch)
    check("B端解析出分块", all(x > 0 for x in bch) and len(bch) > 0, "chunks=%s" % bch)

    # 元数据落库检查
    docs = c.get("/api/v1/knowledge-bases/%s/documents" % CKB, headers=H).json()
    dep = [d for d in docs if d.get("filename") == "个人存款业务.md"]
    meta_ok = bool(dep) and dep[0].get("doc_type") == "利率" and dep[0].get("effective_date") == "2026-01-01"
    check("元数据 doc_type/effective_date 落库", meta_ok, "doc_type=%s eff=%s" % (dep[0].get("doc_type"), dep[0].get("effective_date")) if dep else "未找到")

    # 租户过滤
    cf = c.get("/api/v1/knowledge-bases?tenant=C", headers=H).json()
    bf = c.get("/api/v1/knowledge-bases?tenant=B", headers=H).json()
    check("知识库按 tenant 过滤", all(x["tenant"] == "C" for x in cf) and all(x["tenant"] == "B" for x in bf), "C库数=%d B库数=%d" % (len(cf), len(bf)))

    # 会话
    sc = c.post("/api/v1/chat/sessions", headers=H, json={"title": "C端基线"}).json()["id"]
    sb = c.post("/api/v1/chat/sessions", headers=H, json={"title": "B端基线"}).json()["id"]

    # C 端问答
    ac, rc = ask(c, H, sc, CKB, "定期存款一年利率是多少？")
    check("C端问答命中(1.45%)", "1.45" in ac, ac[:60].replace("\n", " "))
    check("C端回答含出处", "来源" in ac or "《" in ac, "含来源=%s" % ("来源" in ac))

    # B 端问答
    ab, rb = ask(c, H, sb, BKB, "普惠小微信用贷的准入条件是什么？")
    check("B端问答命中(准入/纳税/300)", any(k in ab for k in ("准入", "纳税", "300")), ab[:60].replace("\n", " "))

    # 跨库隔离：在 C 库问 B 类问题，不应返回 B 内部专属标记
    ax, _ = ask(c, H, sc, CKB, "普惠小微信用贷的准入条件是什么？")
    check("跨库隔离(C库不泄露B内部)", ("B端内部" not in ax) and ("禁止外传" not in ax), "answer=%s" % ax[:40].replace("\n", " "))

    # 无答案拒答
    ar, _ = ask(c, H, sc, CKB, "今天北京天气怎么样？")
    refuse_ok = any(k in ar for k in ("没有找到足够相关", "未找到相关依据", "知识库不含", "暂无", "未找到"))
    check("无答案拒答(不乱答)", refuse_ok, "answer=%s" % ar[:40].replace("\n", " "))

    # 清理
    try:
        for d in (cids + bids):
            if d:
                c.delete("/api/v1/documents/%s" % d, headers=H)
        c.delete("/api/v1/chat/sessions/%s" % sc, headers=H)
        c.delete("/api/v1/chat/sessions/%s" % sb, headers=H)
        c.delete("/api/v1/knowledge-bases/%s" % CKB, headers=H)
        c.delete("/api/v1/knowledge-bases/%s" % BKB, headers=H)
        key = load_key()
        if key:
            httpx.request("DELETE", RAGFLOW + "/api/v1/datasets", headers={"Authorization": "Bearer " + key},
                          json={"ids": [CK.get("ragflow_dataset_id"), BK.get("ragflow_dataset_id")]}, timeout=20)
        check("清理测试数据", True)
    except Exception as e:  # noqa: BLE001
        check("清理测试数据", False, str(e))

    finish()


main()