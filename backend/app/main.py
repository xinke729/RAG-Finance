from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

import app.models  # noqa: F401  注册全部 ORM 模型
from app.api.v1.router import api_router
from app.core.config import settings
from app.db.session import Base, engine

APP_VERSION = "0.3.0"
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


def _ensure_columns() -> None:
    """轻量迁移：为已存在的 SQLite 表补齐新增列（create_all 不会 ALTER）。"""
    with engine.connect() as conn:
        def cols(table: str) -> list[str]:
            return [r[1] for r in conn.execute(text(f"PRAGMA table_info({table})"))]

        if "tenant" not in cols("knowledge_bases"):
            conn.execute(
                text("ALTER TABLE knowledge_bases ADD COLUMN tenant VARCHAR(8) DEFAULT 'C'")
            )
        dcols = cols("documents")
        if "doc_type" not in dcols:
            conn.execute(
                text("ALTER TABLE documents ADD COLUMN doc_type VARCHAR(32) DEFAULT ''")
            )
        if "effective_date" not in dcols:
            conn.execute(
                text("ALTER TABLE documents ADD COLUMN effective_date VARCHAR(16) DEFAULT ''")
            )
        conn.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    try:
        _ensure_columns()
    except Exception:
        pass
    yield


app = FastAPI(title=settings.app_name, version=APP_VERSION, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health", tags=["system"])
def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": APP_VERSION,
        "engine_mode": settings.engine_mode,
    }


app.include_router(api_router, prefix=settings.api_v1_prefix)

if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")