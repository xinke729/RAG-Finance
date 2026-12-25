"""父子分块（Parent-Child Chunking）。

- 父块：按章节聚合，控制在 PARENT_MAX 字以内（供回溯完整上下文）。
- 子块：在父块内按 CHILD 字、重叠 OVERLAP 字切分（供向量/检索）。
- 每个父块/子块携带 section / page / parent_id / seq / char_len。
"""
PARENT_MAX = 1200
CHILD = 250
OVERLAP = 50


def build_chunks(blocks: list[dict]) -> list[dict]:
    sections = _sections(blocks)
    parents: list[dict] = []
    for title, page, content in sections:
        for piece in _split(content, PARENT_MAX):
            parents.append({"section": title or "正文", "page": page, "content": piece})

    result: list[dict] = []
    for pi, p in enumerate(parents):
        pid = "P%d" % (pi + 1)
        result.append(
            {
                "parent_id": pid,
                "section": p["section"],
                "page": p["page"],
                "char_len": len(p["content"]),
                "content": p["content"],
                "children": _children(p["content"]),
            }
        )
    return result


def _sections(blocks: list[dict]) -> list[tuple]:
    sections: list[tuple] = []
    cur_title, cur_page, buf = "正文", 1, []

    def flush():
        nonlocal buf
        text = "\n".join(x for x in buf if x.strip())
        if text.strip():
            sections.append((cur_title, cur_page, text))
        buf = []

    for b in blocks:
        if b["type"] == "heading":
            flush()
            cur_title = b["text"]
            cur_page = b.get("page", 1)
        else:
            if not buf:
                cur_page = b.get("page", cur_page)
            buf.append(b["text"])
    flush()
    return sections


def _split(text: str, size: int) -> list[str]:
    text = (text or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    out, buf = [], ""
    for line in text.split("\n"):
        if buf and len(buf) + len(line) + 1 > size:
            out.append(buf.strip())
            buf = line
        else:
            buf = (buf + "\n" + line) if buf else line
    if buf.strip():
        out.append(buf.strip())
    return out


def _children(content: str) -> list[dict]:
    content = (content or "").strip()
    n = len(content)
    if n == 0:
        return []
    if n <= CHILD:
        return [{"child_id": "c1", "seq": 1, "char_len": n, "content": content}]
    out, i, idx = [], 0, 1
    step = CHILD - OVERLAP
    while i < n:
        seg = content[i : i + CHILD]
        out.append({"child_id": "c%d" % idx, "seq": idx, "char_len": len(seg), "content": seg})
        idx += 1
        if i + CHILD >= n:
            break
        i += step
    return out