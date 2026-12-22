"""Retrieval layer of the chatbot (retrieval-augmented generation).

The chatbot answers from two kinds of retrieved evidence:

* structured system data for the tickers in the question (prices, indicators,
  ML forecast, fundamentals, portfolio) – built in ``app._build_rag_context``;
* documents retrieved from this index – news headlines (the CafeF archive and the
  live crawler) and the platform knowledge base in ``knowledge_base/``.

Documents are embedded as TF-IDF vectors over accent-folded Vietnamese text and
ranked by cosine similarity. Every search is filtered by the caller's role
(documents may require a minimum role), by time (nothing published after
``as_of``) and by a minimum similarity, so an unrelated question returns no
source instead of a weak one. Each hit carries a citation number used in the
prompt and returned to the client.
"""
from __future__ import annotations

import csv
import logging
import os
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Iterable, List, Optional, Sequence

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from security import role_allows

log = logging.getLogger(__name__)

APP_DIR = os.path.dirname(os.path.abspath(__file__))
KNOWLEDGE_DIR = os.path.join(APP_DIR, "knowledge_base")
NEWS_ARCHIVE_DIR = os.path.join(os.path.dirname(APP_DIR), "data", "news_history")

MIN_SCORE = 0.20        # minimum cosine similarity of a usable source
SYMBOL_BOOST = 0.15     # ranking bonus for a document about a ticker in the question
CHUNK_CHARS = 700       # target size of a knowledge-base chunk
MIN_TITLE_WORDS = 4     # shorter archived headlines are truncated and skipped

_TICKER = re.compile(r"\b[A-Z]{3}\b")


def fold(text: str) -> str:
    """Lower-case, strip Vietnamese diacritics (đ → d) and collapse whitespace."""
    text = unicodedata.normalize("NFD", (text or "").replace("đ", "d").replace("Đ", "D"))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", text.lower()).strip()


def exact(text: str) -> str:
    """Lower-case NFC text with diacritics kept."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text or "").lower()).strip()


def has_diacritics(text: str) -> bool:
    return fold(text) != exact(text)


# Vietnamese function words that carry no topic (removed before vectorizing)
STOP_WORDS = ["có", "không", "gì", "là", "của", "cho", "và", "các", "những", "được", "trong", "với",
              "này", "đó", "thì", "mà", "như", "khi", "về", "một", "nào", "ra", "vào", "đã", "sẽ",
              "đang", "bị", "tại", "từ", "theo", "nên", "hay", "hỏi", "ạ", "nhé", "phải", "bao", "nhiêu",
              "sao", "thế", "vậy", "tôi", "mình", "bạn", "em", "anh", "chị", "hãy", "giúp", "ơi"]
STOP_WORDS_FOLDED = sorted({fold(w) for w in STOP_WORDS})


@dataclass(frozen=True)
class Document:
    doc_id: str
    title: str
    text: str
    source: str
    kind: str                                  # "news" or "knowledge"
    url: str = ""
    published: Optional[datetime] = None
    symbols: tuple = ()
    min_role: Optional[str] = None             # None = visible to everyone


@dataclass
class Hit:
    cite: int
    doc: Document
    score: float

    def as_dict(self) -> dict:
        d = self.doc
        return {
            "id": self.cite, "title": d.title, "source": d.source, "kind": d.kind, "url": d.url,
            "published": d.published.strftime("%Y-%m-%d %H:%M") if d.published else None,
            "score": round(self.score, 3),
        }


class RetrievalIndex:
    """In-memory vector index with role, time and relevance filters."""

    def __init__(self, documents: Iterable[Document] = (), min_score: float = MIN_SCORE):
        self.min_score = min_score
        self.documents: List[Document] = []
        self._vectorizer = None
        self._vectorizers, self._matrices = {}, {}
        self.add(documents)

    def add(self, documents: Iterable[Document]) -> None:
        seen = {d.doc_id for d in self.documents}
        for d in documents:
            if d.doc_id not in seen and (d.title or d.text):
                self.documents.append(d)
                seen.add(d.doc_id)
        self._vectorizer = None  # rebuilt lazily

    def _build(self) -> None:
        """Two vector spaces: accented text for questions typed with diacritics, folded text for
        questions typed without them, so “phở” never matches “phó” or “phố”."""
        raw = [f"{d.title} {d.text} {' '.join(d.symbols)}" for d in self.documents]
        self._vectorizers, self._matrices = {}, {}
        for mode, norm, stop in (("exact", exact, STOP_WORDS), ("folded", fold, STOP_WORDS_FOLDED)):
            vec = TfidfVectorizer(token_pattern=r"(?u)\b\w+\b", ngram_range=(1, 2), sublinear_tf=True,
                                  stop_words=stop, lowercase=False)
            self._matrices[mode] = vec.fit_transform([norm(x) for x in raw])
            self._vectorizers[mode] = vec
        self._vectorizer = self._vectorizers

    def __len__(self) -> int:
        return len(self.documents)

    def search(self, query: str, k: int = 4, symbols: Sequence[str] = (), role: Optional[str] = None,
               as_of: Optional[datetime] = None) -> List[Hit]:
        if not self.documents or not (query or "").strip():
            return []
        if self._vectorizer is None:
            self._build()
        symbols = {s.upper() for s in symbols} | set(_TICKER.findall(query or ""))
        mode, norm = ("exact", exact) if has_diacritics(query) else ("folded", fold)
        q = self._vectorizers[mode].transform([norm(f"{query} {' '.join(sorted(symbols))}")])
        sims = linear_kernel(q, self._matrices[mode]).ravel()
        as_of = as_of or datetime.now()
        ranked = []
        for i, sim in enumerate(sims):
            if sim <= 0:
                continue
            d = self.documents[i]
            if d.min_role and not role_allows(role, d.min_role):
                continue  # role filter (ACL)
            if d.published and d.published > as_of:
                continue  # point-in-time filter
            about_symbol = bool(symbols.intersection(d.symbols))
            if symbols and d.kind == "news" and not about_symbol:
                continue  # news about another ticker is not evidence for the one asked about
            score = sim + (SYMBOL_BOOST if about_symbol else 0.0)
            if score >= self.min_score:  # relevance threshold: no weak sources
                ranked.append((score, i))

        def recency(i):
            p = self.documents[i].published
            return p.timestamp() if p else 0.0

        ranked.sort(key=lambda x: (-x[0], -recency(x[1])))  # best match first, then newest
        hits, urls = [], set()
        for score, i in ranked:
            d = self.documents[i]
            if d.url and d.url in urls:
                continue
            urls.add(d.url)
            hits.append(Hit(len(hits) + 1, d, float(score)))
            if len(hits) == k:
                break
        return hits


def format_sources(hits: Sequence[Hit]) -> str:
    """Numbered source block for the system prompt."""
    lines = []
    for h in hits:
        d = h.doc
        when = d.published.strftime("%d/%m/%Y") if d.published else "không rõ ngày"
        body = d.text if d.kind == "knowledge" else d.title
        lines.append(f"[{h.cite}] {d.source}, {when}: {body[:600]}" + (f" ({d.url})" if d.url else ""))
    return "\n".join(lines)


def fallback_reply(hits: Sequence[Hit]) -> str:
    """Deterministic answer when the LLM is unavailable: list the retrieved sources."""
    if not hits:
        return ("Trợ lý AI hiện không khả dụng và không tìm thấy nguồn phù hợp với câu hỏi. "
                "Đây chỉ là công cụ tham khảo, không phải khuyến nghị đầu tư.")
    lines = ["Trợ lý AI hiện không khả dụng. Các nguồn liên quan nhất trong hệ thống:"]
    for h in hits:
        d = h.doc
        when = d.published.strftime("%d/%m/%Y") if d.published else ""
        lines.append(f"[{h.cite}] {d.title} – {d.source} {when}".rstrip())
    lines.append("Đây chỉ là công cụ tham khảo, không phải khuyến nghị đầu tư.")
    return "\n".join(lines)


# --------------------------------------------------------------------------- loaders
def _front_matter(raw: str):
    meta = {}
    if raw.startswith("---"):
        end = raw.find("\n---", 3)
        if end != -1:
            for line in raw[3:end].strip().splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    meta[key.strip()] = value.strip()
            raw = raw[end + 4:]
    return meta, raw


def load_knowledge_base(directory: str = KNOWLEDGE_DIR) -> List[Document]:
    """Markdown notes, split into heading-sized chunks; front matter may set title and min_role."""
    docs = []
    if not os.path.isdir(directory):
        return docs
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".md"):
            continue
        with open(os.path.join(directory, name), encoding="utf-8") as fh:
            meta, body = _front_matter(fh.read())
        title = meta.get("title", os.path.splitext(name)[0])
        min_role = meta.get("min_role") or None
        sections = re.split(r"\n(?=#{1,3} )", "\n" + body.strip())
        n = 0
        for sec in sections:
            sec = sec.strip()
            if not sec:
                continue
            heading = sec.splitlines()[0].lstrip("# ").strip() if sec.startswith("#") else ""
            text = sec[len(sec.splitlines()[0]):].strip() if heading else sec
            parts, buf = [], ""
            for para in re.split(r"\n\s*\n", text):
                if buf and len(buf) + len(para) > CHUNK_CHARS:
                    parts.append(buf)
                    buf = ""
                buf = f"{buf}\n\n{para}".strip()
            if buf:
                parts.append(buf)
            for part in parts:
                n += 1
                docs.append(Document(
                    doc_id=f"kb:{name}:{n}", title=f"{title} – {heading}" if heading else title,
                    text=part, source="Knowledge base", kind="knowledge",
                    symbols=tuple(sorted(set(_TICKER.findall(part)))), min_role=min_role))
    return docs


def _parse_time(value) -> Optional[datetime]:
    if not value:
        return None
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    try:
        return datetime.fromisoformat(str(value).strip().replace("Z", "")).replace(tzinfo=None)
    except ValueError:
        return None


def load_news_archive(directory: str = NEWS_ARCHIVE_DIR) -> List[Document]:
    """Headline archive: one CSV per ticker with publish_time, title, url, source."""
    docs = []
    if not os.path.isdir(directory):
        return docs
    for name in sorted(os.listdir(directory)):
        if not name.endswith(".csv"):
            continue
        symbol = os.path.splitext(name)[0].upper()
        with open(os.path.join(directory, name), encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                title = (row.get("title") or "").strip()
                if len(title.split()) < MIN_TITLE_WORDS:
                    continue  # truncated or empty headline: not usable evidence
                url = (row.get("url") or "").strip()
                docs.append(Document(
                    doc_id=f"news:{url or symbol + ':' + title}", title=title, text=title,
                    source=(row.get("source") or "news").strip() or "news", kind="news", url=url,
                    published=_parse_time(row.get("publish_time")), symbols=(symbol,)))
    return docs


def documents_from_articles(articles: Iterable[dict]) -> List[Document]:
    """Articles of the live news crawler (keys vary by source)."""
    docs = []
    for a in articles or []:
        title = (a.get("title") or "").strip()
        if not title:
            continue
        url = (a.get("url") or a.get("link") or "").strip()
        text = f"{title}. {(a.get('description') or a.get('summary') or '').strip()}".strip()
        docs.append(Document(
            doc_id=f"news:{url or title}", title=title, text=text,
            source=(a.get("source") or "news"), kind="news", url=url,
            published=_parse_time(a.get("publish_time") or a.get("published") or a.get("time")),
            symbols=tuple(sorted(set(_TICKER.findall(title))))))
    return docs


# --------------------------------------------------------------------------- shared index
class IndexProvider:
    """Builds the shared index once and refreshes the live-news part every ``ttl`` seconds."""

    def __init__(self, live_articles: Callable[[], Iterable[dict]] = None, ttl: float = 1800,
                 knowledge_dir: str = KNOWLEDGE_DIR, archive_dir: str = NEWS_ARCHIVE_DIR):
        self.live_articles = live_articles
        self.ttl = ttl
        self.knowledge_dir = knowledge_dir
        self.archive_dir = archive_dir
        self._index: Optional[RetrievalIndex] = None
        self._built_at = 0.0
        self._lock = threading.Lock()
        self.last_error: Optional[str] = None

    def get(self) -> RetrievalIndex:
        with self._lock:
            if self._index is None or time.monotonic() - self._built_at > self.ttl:
                docs = load_knowledge_base(self.knowledge_dir) + load_news_archive(self.archive_dir)
                self.last_error = None
                if self.live_articles is not None:
                    try:
                        docs += documents_from_articles(self.live_articles())
                    except Exception as exc:  # reported, never silent
                        self.last_error = f"live news unavailable: {exc}"
                        log.warning("RAG index: %s", self.last_error)
                self._index = RetrievalIndex(docs)
                self._built_at = time.monotonic()
            return self._index
