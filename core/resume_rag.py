import re
import json
import math
import sqlite3
import logging
from contextlib import contextmanager
from pathlib import Path

from core.document_loader import isolated_text, chunk_text

logger = logging.getLogger(__name__)


class ResumeRAG:
    """
    Cloud-backed semantic retrieval:
    - Gemini creates embeddings.
    - SQLite stores text + vectors locally.
    - Python computes cosine similarity.
    This avoids ChromaDB/ONNX Runtime dependencies.
    """

    def __init__(self, embedding_client, persist_dir="vector_db_gemini"):
        self.embedding_client = embedding_client
        self.persist_dir = Path(persist_dir)
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.persist_dir / "resume_vectors.sqlite3"
        self.last_index_mode = None
        self._initialize()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=5)
        try:
            with conn:
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS chunks (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        source_type TEXT NOT NULL,
                        filename TEXT NOT NULL,
                        chunk_text TEXT NOT NULL,
                        embedding TEXT NOT NULL
                    )
                """)
                yield conn
        finally:
            conn.close()

    def _initialize(self):
        with self._connect() as conn:
            conn.commit()

    def resume_name(self):
        with self._connect() as conn:
            row = conn.execute("SELECT filename FROM chunks WHERE source_type='resume' LIMIT 1").fetchone()
        return row[0] if row else None

    def add_file(self, path):
        text = isolated_text(path)
        if len(text) > 200_000:
            raise ValueError("Shorten the resume to under 200,000 characters.")
        chunks = chunk_text(text)
        if not chunks:
            raise ValueError(
                "No readable text was found. If this is a scanned PDF, "
                "we will need to add OCR."
            )

        filename = Path(path).name
        embeddings = [[] for _ in chunks]
        mode = "keyword"
        if hasattr(self.embedding_client, "embed") and getattr(self.embedding_client, "api_key", True):
            try:
                candidate = self.embedding_client.embed(
                    chunks, purpose="document", titles=[filename] * len(chunks)
                )
                if len(candidate) != len(chunks) or any(not self._valid_vector(v) for v in candidate):
                    raise ValueError("Invalid document embeddings")
                if len({len(v) for v in candidate}) != 1:
                    raise ValueError("Inconsistent document embedding sizes")
                embeddings = candidate
                mode = "semantic"
            except Exception as error:
                logger.warning("Resume embedding unavailable (%s); using keyword indexing", type(error).__name__)

        with self._connect() as conn:
            conn.execute("DELETE FROM chunks WHERE source_type = ?", ("resume",))
            conn.executemany(
                """INSERT INTO chunks
                   (source_type, filename, chunk_text, embedding)
                   VALUES (?, ?, ?, ?)""",
                [
                    ("resume", filename, chunk, json.dumps(vector))
                    for chunk, vector in zip(chunks, embeddings)
                ],
            )
            conn.commit()
        self.last_index_mode = mode
        return len(chunks)

    @staticmethod
    def _valid_vector(vector):
        return isinstance(vector, (list, tuple)) and bool(vector) and all(
            isinstance(x, (float, int)) and math.isfinite(x) for x in vector)

    @staticmethod
    def _cosine_similarity(a, b):
        dot = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(y * y for y in b))
        if not norm_a or not norm_b:
            return 0.0
        return dot / (norm_a * norm_b)

    def retrieve(self, question, n_results=4):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT chunk_text, embedding FROM chunks WHERE source_type = ?",
                ("resume",),
            ).fetchall()

        if not rows or n_results <= 0:
            return []
        # Ranking cannot change which sections are sent if they all fit.
        if len(rows) <= n_results:
            return [chunk for chunk, _ in rows]

        def keyword_results():
            terms = set(re.findall(r"\w{3,}", question.casefold()))
            def relevance(row):
                return len(terms.intersection(re.findall(r"\w{3,}", row[0].casefold())))
            return [row[0] for row in sorted(rows, key=relevance, reverse=True)[:n_results]]

        if not hasattr(self.embedding_client, "embed") or not getattr(self.embedding_client, "api_key", True) or any(v == "[]" for _, v in rows):
            return keyword_results()
        try:
            vectors = [json.loads(row[1]) for row in rows]
            if any(not self._valid_vector(v) for v in vectors) or len({len(v) for v in vectors}) != 1:
                return keyword_results()
            query_embedding = self.embedding_client.embed([question], purpose="query")[0]
            if not self._valid_vector(query_embedding) or len(query_embedding) != len(vectors[0]):
                return keyword_results()
            ranked = [(self._cosine_similarity(query_embedding, vector), row[0])
                      for vector, row in zip(vectors, rows)]
            ranked.sort(key=lambda item: item[0], reverse=True)
            return [chunk for score, chunk in ranked[:n_results]]
        except Exception as error:
            logger.warning("Resume query embedding unavailable (%s); using keyword retrieval", type(error).__name__)
            return keyword_results()
