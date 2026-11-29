"""Policy retrieval: markdown section chunking + BM25, with optional dense
retrieval fused by Reciprocal Rank Fusion (RRF)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from rank_bm25 import BM25Okapi

_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_STOP = {
    "the", "a", "an", "and", "or", "of", "to", "is", "are", "be", "for", "on",
    "in", "with", "by", "must", "may", "any", "every", "this", "that", "as",
    "at", "from", "it", "its", "i", "need", "please", "want", "after",
    "since", "cannot", "can", "not", "today", "morning", "again", "all",
}


def tokenize(text: str) -> list[str]:
    tokens = _TOKEN.findall(text.lower())
    out: list[str] = []
    for tok in tokens:
        if tok in _STOP:
            continue
        out.append(tok)
        if "-" in tok:  # index "finance-db" as both the compound and parts
            out.extend(p for p in tok.split("-") if p not in _STOP)
    return out


@dataclass(frozen=True)
class PolicyChunk:
    chunk_id: str
    policy_id: str
    title: str
    section: str
    text: str

    @property
    def citation(self) -> str:
        return f"{self.policy_id} §{self.section}"


def chunk_markdown(path: Path) -> list[PolicyChunk]:
    """Split a policy file into one chunk per '## ' section."""
    raw = path.read_text(encoding="utf-8")
    title_match = re.search(r"^# (.+)$", raw, re.M)
    title = title_match.group(1).strip() if title_match else path.stem
    pid_match = re.search(r"\(([A-Z]+-\d+)\)", title)
    policy_id = pid_match.group(1) if pid_match else path.stem
    chunks: list[PolicyChunk] = []
    for match in re.finditer(r"^## (.+?)\n(.*?)(?=^## |\Z)", raw, re.M | re.S):
        heading, body = match.group(1).strip(), match.group(2).strip()
        number = heading.split(".")[0].strip()
        chunks.append(
            PolicyChunk(
                chunk_id=f"{policy_id}:{number}",
                policy_id=policy_id,
                title=title,
                section=heading,
                text=body,
            )
        )
    return chunks


class DenseEncoder(Protocol):
    def rank(self, query: str, texts: list[str]) -> list[int]: ...


class FastEmbedEncoder:
    """Optional dense ranker; used only if `fastembed` is installed."""

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5") -> None:
        from fastembed import TextEmbedding  # type: ignore

        self._model = TextEmbedding(model_name)
        self._cache: dict[str, list[float]] = {}

    def _embed(self, texts: list[str]) -> list[list[float]]:
        missing = [t for t in texts if t not in self._cache]
        if missing:
            for t, v in zip(missing, self._model.embed(missing)):
                self._cache[t] = list(v)
        return [self._cache[t] for t in texts]

    def rank(self, query: str, texts: list[str]) -> list[int]:
        q = self._embed([query])[0]
        docs = self._embed(texts)
        scores = [sum(a * b for a, b in zip(q, d)) for d in docs]
        return sorted(range(len(texts)), key=lambda i: scores[i], reverse=True)


def reciprocal_rank_fusion(rankings: list[list[int]], k: int = 60) -> list[int]:
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, idx in enumerate(ranking):
            scores[idx] = scores.get(idx, 0.0) + 1.0 / (k + rank + 1)
    return sorted(scores, key=lambda i: scores[i], reverse=True)


@dataclass
class RetrievedChunk:
    chunk: PolicyChunk
    score: float


class PolicyRetriever:
    def __init__(
        self,
        policy_dir: str | Path,
        dense: DenseEncoder | None = None,
    ) -> None:
        self.chunks: list[PolicyChunk] = []
        for path in sorted(Path(policy_dir).glob("*.md")):
            self.chunks.extend(chunk_markdown(path))
        if not self.chunks:
            raise ValueError(f"No policy chunks found in {policy_dir}")
        corpus = [tokenize(f"{c.title} {c.section} {c.text}") for c in self.chunks]
        self._bm25 = BM25Okapi(corpus)
        self._dense = dense

    def search(self, query: str, top_k: int = 4) -> list[RetrievedChunk]:
        q_tokens = tokenize(query)
        bm25_scores = self._bm25.get_scores(q_tokens)
        bm25_rank = sorted(
            range(len(self.chunks)), key=lambda i: bm25_scores[i], reverse=True
        )
        if self._dense is not None:
            texts = [c.text for c in self.chunks]
            fused = reciprocal_rank_fusion([bm25_rank, self._dense.rank(query, texts)])
        else:
            fused = [i for i in bm25_rank if bm25_scores[i] > 0]
        return [
            RetrievedChunk(self.chunks[i], float(bm25_scores[i])) for i in fused[:top_k]
        ]


_default: PolicyRetriever | None = None


def get_retriever() -> PolicyRetriever:
    global _default
    if _default is None:
        from app.config import get_settings

        dense = None
        try:
            dense = FastEmbedEncoder()
        except Exception:  # fastembed missing or model not downloadable
            dense = None
        _default = PolicyRetriever(get_settings().policy_dir, dense=dense)
    return _default
