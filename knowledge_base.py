import hashlib
import sqlite3
import os

import chromadb
from chromadb.config import Settings
from chromadb.utils import embedding_functions
from langchain_text_splitters import RecursiveCharacterTextSplitter

import config

# ============================================================
# SQLite 初始化
# ============================================================

DB_DIR = config.DATA_DIR
DB_PATH = config.DB_PATH


def _get_conn():
    os.makedirs(DB_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db():
    conn = _get_conn()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS md5_records (
            hash TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE INDEX IF NOT EXISTS idx_created_at
        ON md5_records(created_at)
    """)
    conn.commit()
    conn.close()


# 模块加载时自动初始化数据库
init_db()

# ============================================================
# MD5 判重函数
# ============================================================


def getInto_md5(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def check_md5(md5_hash: str) -> bool:
    conn = _get_conn()
    row = conn.execute(
        "SELECT 1 FROM md5_records WHERE hash = ?", (md5_hash,)
    ).fetchone()
    conn.close()
    return row is not None


def save_md5(md5_hash: str, source: str) -> None:
    conn = _get_conn()
    conn.execute(
        "INSERT OR IGNORE INTO md5_records (hash, source) VALUES (?, ?)",
        (md5_hash, source),
    )
    conn.commit()
    conn.close()


def delete_md5_by_source(source: str) -> int:
    conn = _get_conn()
    cur = conn.execute(
        "DELETE FROM md5_records WHERE source = ?", (source,)
    )
    deleted = cur.rowcount
    conn.commit()
    conn.close()
    return deleted


# ============================================================
# KnowledgeBaseService
# ============================================================


class KnowledgeBaseService:
    def __init__(self, persist_dir: str | None = None):
        if persist_dir is None:
            persist_dir = config.CHROMA_DIR
        self.ef = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="paraphrase-multilingual-MiniLM-L12-v2"
        )
        self.client = chromadb.PersistentClient(
            path=persist_dir,
            settings=Settings(anonymized_telemetry=False),
        )
        self.collection = self.client.get_or_create_collection(
            config.CHROMA_COLLECTION, embedding_function=self.ef
        )

        self.splitter = RecursiveCharacterTextSplitter(
            chunk_size=config.CHUNK_SIZE,
            chunk_overlap=config.CHUNK_OVERLAP,
            separators=config.SEPARATORS,
        )

    def upload_str(self, text: str, source: str = "manual") -> dict:
        md5_hash = getInto_md5(text)

        if check_md5(md5_hash):
            return {"status": "skipped", "hash": md5_hash}

        chunks = self.splitter.split_text(text)
        if not chunks:
            return {"status": "empty", "hash": md5_hash}

        ids = [f"{md5_hash}_{i}" for i in range(len(chunks))]
        self.collection.add(
            documents=chunks,
            ids=ids,
            metadatas=[{"source": source, "hash": md5_hash}] * len(chunks),
        )

        save_md5(md5_hash, source)

        return {"status": "ok", "hash": md5_hash, "chunks": len(chunks)}

    def delete_by_source(self, source: str) -> dict:
        """Delete all vectors and MD5 records for a given source file."""
        try:
            results = self.collection.get(
                where={"source": source},
                include=["documents"],
            )
            ids = results.get("ids", [])
            if ids:
                self.collection.delete(ids=ids)
        except Exception:
            pass

        md5_deleted = delete_md5_by_source(source)
        return {"status": "ok", "vectors_deleted": len(results.get("ids", [])), "md5_deleted": md5_deleted}

    def rebuild_from_files(self, data_dir: str | None = None) -> dict:
        if data_dir is None:
            data_dir = config.DATA_DIR
        if not os.path.isdir(data_dir):
            return {"status": "error", "message": f"目录不存在: {data_dir}"}

        files = [
            f for f in os.listdir(data_dir)
            if os.path.isfile(os.path.join(data_dir, f))
        ]

        total = 0
        skipped = 0
        for filename in files:
            filepath = os.path.join(data_dir, filename)
            text = _read_file(filepath)
            if not text:
                continue
            result = self.upload_str(text, source=filename)
            if result["status"] == "ok":
                total += result.get("chunks", 0)
            elif result["status"] == "skipped":
                skipped += 1

        return {
            "status": "ok",
            "files": len(files),
            "indexed": total,
            "skipped": skipped,
        }


# ============================================================
# 文件读取工具
# ============================================================

TEXT_EXTS = config.TEXT_EXTS


def _read_file(filepath: str) -> str | None:
    ext = os.path.splitext(filepath)[1].lower()
    try:
        if ext == ".docx":
            from docx import Document
            doc = Document(filepath)
            paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
            return "\n\n".join(paragraphs)
        if ext == ".pdf":
            import fitz
            doc = fitz.open(filepath)
            pages = [page.get_text() for page in doc]
            doc.close()
            text = "\n\n".join(p for p in pages if p.strip())
            return text or None
        if ext in TEXT_EXTS:
            with open(filepath, "r", encoding="utf-8") as f:
                return f.read()
        with open(filepath, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return None
