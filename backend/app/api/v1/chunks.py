import os

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.v1.auth import get_current_user
from app.db.session import get_db
from app.models.chunk import Chunk
from app.models.document import Document
from app.schemas.auth import CurrentUser
from app.schemas.chunk import ChunkPreviewRequest
from app.services.parent_child import build_chunks
from app.services.parser import parse_document

router = APIRouter(tags=["chunks"])


def _get_doc(db: Session, doc_id: str) -> Document:
    doc = db.get(Document, doc_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    return doc


@router.post("/documents/{doc_id}/chunk")
def make_chunks(
    doc_id: str,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    doc = _get_doc(db, doc_id)
    if not doc.file_path or not os.path.exists(doc.file_path):
        raise HTTPException(status_code=400, detail="原始文件不存在，无法分块（请重新上传）")
    blocks = parse_document(doc.file_path)
    parents = build_chunks(blocks)

    db.execute(delete(Chunk).where(Chunk.document_id == doc_id))
    db.commit()

    pc = cc = 0
    for p in parents:
        db.add(
            Chunk(
                document_id=doc_id,
                kb_id=doc.kb_id,
                type="parent",
                parent_id=p["parent_id"],
                section=p["section"],
                page=p["page"],
                seq=0,
                char_len=p["char_len"],
                content=p["content"],
            )
        )
        pc += 1
        for ch in p["children"]:
            db.add(
                Chunk(
                    document_id=doc_id,
                    kb_id=doc.kb_id,
                    type="child",
                    parent_id=p["parent_id"],
                    section=p["section"],
                    page=p["page"],
                    seq=ch["seq"],
                    char_len=ch["char_len"],
                    content=ch["content"],
                )
            )
            cc += 1
    db.commit()
    return {"document_id": doc_id, "blocks": len(blocks), "parents": pc, "children": cc}


@router.get("/documents/{doc_id}/tree")
def get_tree(
    doc_id: str,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    doc = _get_doc(db, doc_id)
    rows = (
        db.execute(
            select(Chunk)
            .where(Chunk.document_id == doc_id)
            .order_by(Chunk.parent_id, Chunk.type, Chunk.seq)
        )
        .scalars()
        .all()
    )
    parents: dict[str, dict] = {}
    order: list[str] = []
    for c in rows:
        if c.type == "parent":
            parents[c.parent_id] = {
                "parent_id": c.parent_id,
                "section": c.section,
                "page": c.page,
                "char_len": c.char_len,
                "content": c.content,
                "children": [],
            }
            order.append(c.parent_id)
    for c in rows:
        if c.type == "child" and c.parent_id in parents:
            parents[c.parent_id]["children"].append(
                {
                    "child_id": "%s-c%d" % (c.parent_id, c.seq),
                    "seq": c.seq,
                    "page": c.page,
                    "char_len": c.char_len,
                    "content": c.content,
                }
            )
    return {
        "document_id": doc_id,
        "filename": doc.filename,
        "parents": [parents[pid] for pid in order],
    }


def _score(question: str, content: str) -> float:
    q = (question or "").strip()
    content = content or ""
    if not q:
        return 0.0
    grams = [q[i : i + 2] for i in range(len(q) - 1)] or [q]
    hit = sum(1 for g in grams if g in content)
    score = hit / max(1, len(grams))
    if q in content:
        score += 0.5
    return score


@router.post("/documents/{doc_id}/chunk_retrieve")
def chunk_retrieve(
    doc_id: str,
    body: ChunkPreviewRequest,
    db: Session = Depends(get_db),
    _: CurrentUser = Depends(get_current_user),
):
    _get_doc(db, doc_id)
    children = (
        db.execute(
            select(Chunk).where(Chunk.document_id == doc_id, Chunk.type == "child")
        )
        .scalars()
        .all()
    )
    if not children:
        raise HTTPException(status_code=400, detail="请先生成分块")
    best, best_score = None, -1.0
    for c in children:
        s = _score(body.question, c.content)
        if s > best_score:
            best, best_score = c, s
    parent = (
        db.execute(
            select(Chunk).where(
                Chunk.document_id == doc_id,
                Chunk.type == "parent",
                Chunk.parent_id == best.parent_id,
            )
        )
        .scalars()
        .first()
    )
    return {
        "question": body.question,
        "score": round(best_score, 3),
        "matched_child": {
            "child_id": "%s-c%d" % (best.parent_id, best.seq),
            "seq": best.seq,
            "page": best.page,
            "char_len": best.char_len,
            "content": best.content,
        },
        "parent": {
            "parent_id": parent.parent_id if parent else best.parent_id,
            "section": parent.section if parent else best.section,
            "page": parent.page if parent else best.page,
            "char_len": parent.char_len if parent else 0,
            "content": parent.content if parent else "",
        },
    }