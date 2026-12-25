from pydantic import BaseModel


class ChunkPreviewRequest(BaseModel):
    question: str


class ChildOut(BaseModel):
    child_id: str
    seq: int
    page: int
    char_len: int
    content: str


class ParentOut(BaseModel):
    parent_id: str
    section: str
    page: int
    char_len: int
    content: str
    children: list[ChildOut] = []