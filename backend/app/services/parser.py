"""文档解析：MD/TXT/DOCX/PDF → 结构化 blocks（纯 Python，无本地编译依赖）。

block = {"type": "heading|text|table", "text": str, "page": int, "level": int?}
"""
import os
import re
import zipfile
from xml.etree import ElementTree as ET

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def parse_document(path: str) -> list[dict]:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".md", ".markdown", ".txt"):
        with open(path, encoding="utf-8", errors="ignore") as f:
            return _parse_text(f.read(), md=ext != ".txt")
    if ext == ".pdf":
        return _parse_pdf(path)
    if ext == ".docx":
        return _parse_docx(path)
    with open(path, encoding="utf-8", errors="ignore") as f:
        return _parse_text(f.read(), md=False)


def _parse_text(text: str, md: bool = True) -> list[dict]:
    blocks: list[dict] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if md:
            m = re.match(r"^(#{1,6})\s+(.*)$", line)
            if m:
                blocks.append({"type": "heading", "level": len(m.group(1)), "text": m.group(2).strip(), "page": 1})
                i += 1
                continue
        if line.strip().startswith("|"):
            tbl = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                tbl.append(lines[i].strip())
                i += 1
            blocks.append({"type": "table", "text": "\n".join(tbl), "page": 1})
            continue
        if line.strip():
            blocks.append({"type": "text", "text": line.strip(), "page": 1})
        i += 1
    return blocks


def _parse_pdf(path: str) -> list[dict]:
    """用 pdfminer.six（纯 Python）逐页抽取文本。表格结构化还原留待后续阶段。"""
    from pdfminer.high_level import extract_pages
    from pdfminer.layout import LTTextContainer

    blocks: list[dict] = []
    for pno, layout in enumerate(extract_pages(path), start=1):
        for element in layout:
            if isinstance(element, LTTextContainer):
                for line in element.get_text().splitlines():
                    if line.strip():
                        blocks.append({"type": "text", "text": line.strip(), "page": pno})
    return blocks


def _parse_docx(path: str) -> list[dict]:
    """用标准库 zipfile + xml 解析 docx 的段落与表格（不依赖 lxml/python-docx）。"""
    blocks: list[dict] = []
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml")
    except (KeyError, zipfile.BadZipFile):
        return blocks
    root = ET.fromstring(xml)
    body = root.find(_W + "body")
    if body is None:
        return blocks
    for el in body:
        tag = el.tag.split("}")[-1]
        if tag == "p":
            txt = "".join(t.text or "" for t in el.iter(_W + "t")).strip()
            if txt:
                blocks.append({"type": "text", "text": txt, "page": 1})
        elif tag == "tbl":
            rows = []
            for tr in el.findall(_W + "tr"):
                cells = []
                for tc in tr.findall(_W + "tc"):
                    ct = "".join(t.text or "" for t in tc.iter(_W + "t")).strip()
                    cells.append(ct)
                if cells:
                    rows.append("| " + " | ".join(cells) + " |")
            if rows:
                blocks.append({"type": "table", "text": "\n".join(rows), "page": 1})
    return blocks