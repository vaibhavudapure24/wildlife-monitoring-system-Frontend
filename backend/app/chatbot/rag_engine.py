"""
Retrieval-Augmented Generation (RAG) Engine for DroneAI Assistant.

Indexes actual project documentation, ROS 2 package READMEs, configuration YAMLs,
reports, and uploaded PDFs (via `pypdf`). Uses FAISS when available or scikit-learn
TF-IDF cosine similarity otherwise, and always returns explicit file citations.
"""

from __future__ import annotations

import glob
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from utils.logger import get_logger

logger = get_logger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[3]
_BACKEND_DIR = _REPO_ROOT / "backend"


@dataclass
class DocChunk:
    source: str
    chunk_index: int
    text: str


class RAGEngine:
    """Thread-safe local vector retrieval index over repository docs and uploaded PDFs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.chunks: List[DocChunk] = []
        self.documents: List[str] = []
        self.skipped_files: List[str] = []
        self._vectorizer: TfidfVectorizer | None = None
        self._matrix: Any = None
        self._faiss_index: Any = None
        self._upload_dir = _BACKEND_DIR / "outputs" / "rag_docs"
        self._upload_dir.mkdir(parents=True, exist_ok=True)
        self.build_index()

    @staticmethod
    def _split_text(text: str, chunk_size: int = 750, overlap: int = 120) -> List[str]:
        clean = " ".join(text.split())
        if not clean:
            return []
        out: List[str] = []
        start = 0
        while start < len(clean):
            end = min(len(clean), start + chunk_size)
            out.append(clean[start:end])
            if end == len(clean):
                break
            start = max(start + 1, end - overlap)
        return out

    @staticmethod
    def _read_pdf_text(path: Path) -> str:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        pages = [p.extract_text() or "" for p in reader.pages]
        return "\n".join(pages)

    def _gather_files(self) -> List[Path]:
        patterns = [
            str(_REPO_ROOT / "README.md"),
            str(_BACKEND_DIR / "README.md"),
            str(_BACKEND_DIR / "configs" / "*.yaml"),
            str(_REPO_ROOT / "GCS" / "README.md"),
            str(_REPO_ROOT / "GCS" / "ros2_ws" / "*.md"),
            str(_REPO_ROOT / "GCS" / "ros2_ws" / "src" / "*" / "README.md"),
            str(_REPO_ROOT / "GCS" / "ros2_ws" / "src" / "*" / "config" / "*.yaml"),
            str(self._upload_dir / "*"),
        ]
        files: List[Path] = []
        seen = set()
        for pat in patterns:
            for m in sorted(glob.glob(pat)):
                p = Path(m)
                if p.is_file() and p not in seen and p.suffix.lower() in {".md", ".txt", ".yaml", ".yml", ".pdf", ".csv"}:
                    seen.add(p)
                    files.append(p)
        return files

    def build_index(self) -> None:
        files = self._gather_files()
        chunks: List[DocChunk] = []
        docs: List[str] = []
        skipped: List[str] = []

        for path in files:
            rel = str(path.relative_to(_REPO_ROOT)) if _REPO_ROOT in path.parents else path.name
            try:
                if path.suffix.lower() == ".pdf":
                    raw = self._read_pdf_text(path)
                else:
                    raw = path.read_text(encoding="utf-8", errors="ignore")
                parts = self._split_text(raw)
                if parts:
                    docs.append(rel)
                    for idx, txt in enumerate(parts):
                        chunks.append(DocChunk(source=rel, chunk_index=idx, text=txt))
                else:
                    skipped.append(rel)
            except Exception as exc:
                skipped.append(rel)
                logger.warning(f"RAG skipped unreadable file {path}: {exc}")

        with self._lock:
            self.chunks = chunks
            self.documents = docs
            self.skipped_files = skipped
            if not chunks:
                self._vectorizer = None
                self._matrix = None
                self._faiss_index = None
                return

            corpus = [c.text for c in chunks]
            vec = TfidfVectorizer(stop_words="english", max_features=2048)
            mat = vec.fit_transform(corpus)
            self._vectorizer = vec
            self._matrix = mat
            self._faiss_index = None

            # Use FAISS inner-product index if installed
            try:
                import faiss  # type: ignore

                dense = mat.toarray().astype(np.float32)
                faiss.normalize_L2(dense)
                idx = faiss.IndexFlatIP(dense.shape[1])
                idx.add(dense)
                self._faiss_index = idx
            except Exception:
                pass

    def ingest_uploaded_file(self, filename: str, content: bytes) -> Dict[str, Any]:
        safe_name = os.path.basename(filename).replace(" ", "_")
        dest = self._upload_dir / safe_name
        dest.write_bytes(content)
        self.build_index()
        was_skipped = any(safe_name in s for s in self.skipped_files)
        return {
            "filename": safe_name,
            "indexed_chunks": len(self.chunks),
            "documents_count": len(self.documents),
            "warning": (
                f"{safe_name} contains no selectable text (scanned/image PDF) and could not be text-indexed."
                if was_skipped
                else None
            ),
        }

    def query(self, question: str, top_k: int = 3) -> List[Dict[str, Any]]:
        with self._lock:
            if not self.chunks or self._vectorizer is None or self._matrix is None:
                return []

            q_vec = self._vectorizer.transform([question])
            if self._faiss_index is not None:
                import faiss  # type: ignore

                qd = q_vec.toarray().astype(np.float32)
                faiss.normalize_L2(qd)
                scores_arr, idxs_arr = self._faiss_index.search(qd, min(top_k, len(self.chunks)))
                pairs = [(int(i), float(s)) for i, s in zip(idxs_arr[0], scores_arr[0]) if i >= 0]
            else:
                sims = (self._matrix @ q_vec.T).toarray().ravel()
                top_idx = np.argsort(sims)[::-1][:top_k]
                pairs = [(int(i), float(sims[i])) for i in top_idx]

            results: List[Dict[str, Any]] = []
            for idx, score in pairs:
                if score <= 0.04:
                    continue
                ch = self.chunks[idx]
                results.append({
                    "source": ch.source,
                    "chunk_index": ch.chunk_index,
                    "score": round(score, 4),
                    "excerpt": ch.text[:360],
                })
            return results


rag_engine = RAGEngine()
