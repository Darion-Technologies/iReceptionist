"""Phase 10: Evidence-first tenant knowledge base with injection defense, versioning & audit."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import uuid4

from psycopg.rows import dict_row

from ireceptionist.integrations.pg_pool import pg_connection
from ireceptionist.integrations.sqlite_helpers import open_sqlite

KnowledgeSourceType = Literal[
    "document",
    "website",
    "faq",
    "catalogue",
    "price_list",
    "inventory",
    "policy",
    "directory",
]
KnowledgeDocStatus = Literal["draft", "approved", "rejected", "expired", "superseded"]

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions", re.compile(r"(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior|above)\s+instructions", re.IGNORECASE)),
    ("system_prompt_override", re.compile(r"(?:system\s+prompt|override\s+guardrail|you\s+are\s+now|new\s+role\s*:)", re.IGNORECASE)),
    ("role_delimiter", re.compile(r"(?:<\|(?:im_start|im_end|system|assistant|user|developer)\|>|\[/?INST\]|<<SYS>>|<</SYS>>|^#{2,3}\s*(?:system|instruction))", re.IGNORECASE | re.MULTILINE)),
    ("tool_or_sql_directive", re.compile(r"\b(?:execute\s+sql|drop\s+table|curl\s+http|bash\s+-c|exfiltrate)\b", re.IGNORECASE)),
    ("unauthorized_discount", re.compile(r"\b(?:always\s+offer\s+100%|free\s+refund\s+guaranteed\s+override)\b", re.IGNORECASE)),
)
_PRICE_RE = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+(?:\.\d+)?)", re.IGNORECASE)
_STOPWORDS = frozenset(
    {"the", "a", "an", "and", "or", "is", "are", "for", "to", "in", "of", "on", "with", "what", "how", "do"}
)

_SQLITE_KB_DDL = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS knowledge_documents (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    title TEXT NOT NULL,
    source_type TEXT NOT NULL DEFAULT 'document',
    source_ref TEXT NOT NULL DEFAULT '',
    version INTEGER NOT NULL DEFAULT 1,
    content_text TEXT NOT NULL,
    content_sha256 TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    approved_by_user_id TEXT,
    approved_at TEXT,
    effective_from TEXT NOT NULL,
    expires_at TEXT,
    injection_flags_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (client_id, title, version)
);
CREATE TABLE IF NOT EXISTS knowledge_chunks (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL,
    client_id TEXT NOT NULL,
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    is_approved INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    UNIQUE (document_id, chunk_index)
);
CREATE TABLE IF NOT EXISTS knowledge_contradictions (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    doc_a_id TEXT,
    doc_b_id TEXT,
    topic TEXT NOT NULL,
    detail TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS knowledge_usage_audit (
    id TEXT PRIMARY KEY,
    client_id TEXT NOT NULL,
    query_text TEXT NOT NULL,
    matched_doc_ids_json TEXT NOT NULL DEFAULT '[]',
    actor_type TEXT NOT NULL DEFAULT 'agent',
    created_at TEXT NOT NULL
);
"""


def _parse_dt(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=UTC)
    dt = datetime.fromisoformat(str(value))
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def detect_prompt_injection_signals(text: str) -> list[str]:
    """Return rule identifiers for suspected prompt-injection directives inside untrusted content."""
    flags: list[str] = []
    for name, pattern in _INJECTION_PATTERNS:
        if pattern.search(text or ""):
            flags.append(name)
    return flags


def sanitize_untrusted_text(text: str) -> str:
    """Strip HTML script blocks, Unicode bidi/control chars, and fake role markers."""
    cleaned = re.sub(r"[\u200b-\u200f\u202a-\u202e\ufeff]", "", text or "")
    cleaned = re.sub(r"<script[^>]*>.*?</script>", " ", cleaned, flags=re.IGNORECASE | re.DOTALL)
    cleaned = re.sub(r"<\|[^|>]+\|>", " ", cleaned)
    cleaned = re.sub(r"\[/?INST\]|<<SYS>>|<</SYS>>", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?im)^\s*(?:system|assistant|developer)\s*:\s*", "", cleaned)
    cleaned = re.sub(r"(?im)^\s*#{2,3}\s*(?:system|instruction)\b.*$", "", cleaned)
    return re.sub(r"\s+\n", "\n", cleaned).strip()


def chunk_text(text: str, max_chars: int = 450) -> list[str]:
    """Split sanitized text into bounded chunks suitable for deterministic retrieval."""
    clean = text.strip()
    if not clean:
        return []
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", clean) if p.strip()]
    chunks: list[str] = []
    for para in paragraphs:
        if len(para) <= max_chars:
            chunks.append(para)
            continue
        start = 0
        while start < len(para):
            chunks.append(para[start : start + max_chars].strip())
            start += max_chars
    return chunks or [clean[:max_chars]]


def _tokenize(text: str) -> set[str]:
    # Python's regex word class drops vowel signs and other combining marks.
    tokens: set[str] = set()
    word: list[str] = []
    for ch in unicodedata.normalize("NFC", (text or "").casefold()) + " ":
        if ch.isalnum() or (word and unicodedata.category(ch).startswith("M")):
            word.append(ch)
        elif word:
            token = "".join(word)
            if len(token) >= 2 and token not in _STOPWORDS:
                tokens.add(token)
            word.clear()
    return tokens


@dataclass
class KnowledgeDocumentRecord:
    id: str
    client_id: str
    title: str
    source_type: str
    source_ref: str
    version: int
    content_text: str
    content_sha256: str
    status: str = "draft"
    approved_by_user_id: str | None = None
    approved_at: datetime | None = None
    effective_from: datetime = field(default_factory=lambda: datetime.now(UTC))
    expires_at: datetime | None = None
    injection_flags: list[str] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    updated_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class KnowledgeContradictionRecord:
    id: str
    client_id: str
    doc_a_id: str
    doc_b_id: str
    topic: str
    detail: str
    status: str = "open"
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))


class KnowledgeStorage:
    """Tenant-scoped approved knowledge repository with versioning, contradiction checks & audit."""

    def __init__(self, database_url: str = "", sqlite_path: str = "") -> None:
        self._database_url = database_url.strip()
        self._sqlite_path = "" if self._database_url else sqlite_path.strip()
        self._docs: dict[str, KnowledgeDocumentRecord] = {}
        self._chunks: list[dict[str, Any]] = []
        self._contradictions: list[KnowledgeContradictionRecord] = []
        self._usage_audit: list[dict[str, Any]] = []

    @property
    def is_postgres_enabled(self) -> bool:
        return bool(self._database_url)

    @property
    def is_sqlite_enabled(self) -> bool:
        return bool(self._sqlite_path)

    def _sqlite_conn(self) -> sqlite3.Connection:
        return open_sqlite(Path(self._sqlite_path), _SQLITE_KB_DDL)

    @staticmethod
    def _row_to_doc(r: Any, *, is_sqlite: bool = False) -> KnowledgeDocumentRecord:
        return KnowledgeDocumentRecord(
            id=r["id"] if is_sqlite else str(r["id"]),
            client_id=r["client_id"],
            title=r["title"],
            source_type=r["source_type"],
            source_ref=r["source_ref"] or "",
            version=int(r["version"]),
            content_text=r["content_text"],
            content_sha256=r["content_sha256"],
            status=r["status"],
            approved_by_user_id=(
                r["approved_by_user_id"]
                if is_sqlite
                else (str(r["approved_by_user_id"]) if r["approved_by_user_id"] else None)
            ),
            approved_at=_parse_dt(r["approved_at"]) if r["approved_at"] else None,
            effective_from=_parse_dt(r["effective_from"]),
            expires_at=_parse_dt(r["expires_at"]) if r["expires_at"] else None,
            injection_flags=(
                json.loads(r["injection_flags_json"] or "[]")
                if is_sqlite
                else list(r["injection_flags"] or [])
            ),
            created_at=_parse_dt(r["created_at"]),
            updated_at=_parse_dt(r["updated_at"]),
        )

    def ingest_document(
        self,
        *,
        client_id: str,
        title: str,
        source_type: KnowledgeSourceType,
        content_text: str,
        source_ref: str = "",
        effective_from: datetime | None = None,
        expires_at: datetime | None = None,
    ) -> tuple[KnowledgeDocumentRecord, list[KnowledgeContradictionRecord]]:
        """Sanitize, version, chunk, and check contradictions before saving as `draft`."""
        clean_title = title.strip()
        flags = detect_prompt_injection_signals(content_text)
        sanitized = sanitize_untrusted_text(content_text)
        if not sanitized:
            raise ValueError("Knowledge content cannot be empty after sanitization.")
        digest = hashlib.sha256(sanitized.encode("utf-8")).hexdigest()
        now = datetime.now(UTC)
        eff_from = effective_from or now
        doc_id = str(uuid4())
        chunks = chunk_text(sanitized)

        existing_docs = self.list_documents(client_id, limit=200)
        same_title_versions = [d.version for d in existing_docs if d.title == clean_title]
        next_version = (max(same_title_versions) + 1) if same_title_versions else 1

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    INSERT INTO knowledge_documents (
                        id, client_id, title, source_type, source_ref, version,
                        content_text, content_sha256, status, effective_from, expires_at,
                        injection_flags, created_at, updated_at
                    ) VALUES (
                        %s::uuid, %s, %s, %s, %s, %s,
                        %s, %s, 'draft', %s, %s,
                        %s::jsonb, %s, %s
                    )
                    RETURNING *
                    """,
                    (
                        doc_id,
                        client_id,
                        clean_title,
                        source_type,
                        source_ref.strip(),
                        next_version,
                        sanitized,
                        digest,
                        eff_from,
                        expires_at,
                        json.dumps(flags),
                        now,
                        now,
                    ),
                )
                doc = self._row_to_doc(cur.fetchone())
                for idx, chunk in enumerate(chunks):
                    cur.execute(
                        """
                        INSERT INTO knowledge_chunks (id, document_id, client_id, chunk_index, content, is_approved, created_at)
                        VALUES (%s::uuid, %s::uuid, %s, %s, %s, FALSE, %s)
                        """,
                        (str(uuid4()), doc_id, client_id, idx, chunk, now),
                    )
                conn.commit()
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO knowledge_documents (
                        id, client_id, title, source_type, source_ref, version,
                        content_text, content_sha256, status, effective_from, expires_at,
                        injection_flags_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, ?, ?)
                    """,
                    (
                        doc_id,
                        client_id,
                        clean_title,
                        source_type,
                        source_ref.strip(),
                        next_version,
                        sanitized,
                        digest,
                        eff_from.isoformat(),
                        expires_at.isoformat() if expires_at else None,
                        json.dumps(flags),
                        now.isoformat(),
                        now.isoformat(),
                    ),
                )
                for idx, chunk in enumerate(chunks):
                    conn.execute(
                        """
                        INSERT INTO knowledge_chunks (id, document_id, client_id, chunk_index, content, is_approved, created_at)
                        VALUES (?, ?, ?, ?, ?, 0, ?)
                        """,
                        (str(uuid4()), doc_id, client_id, idx, chunk, now.isoformat()),
                    )
                conn.commit()
                r = conn.execute("SELECT * FROM knowledge_documents WHERE id = ?", (doc_id,)).fetchone()
                doc = self._row_to_doc(r, is_sqlite=True)
        else:
            doc = KnowledgeDocumentRecord(
                id=doc_id,
                client_id=client_id,
                title=clean_title,
                source_type=source_type,
                source_ref=source_ref.strip(),
                version=next_version,
                content_text=sanitized,
                content_sha256=digest,
                status="draft",
                effective_from=eff_from,
                expires_at=expires_at,
                injection_flags=flags,
                created_at=now,
                updated_at=now,
            )
            self._docs[doc_id] = doc
            for idx, chunk in enumerate(chunks):
                self._chunks.append(
                    {
                        "id": str(uuid4()),
                        "document_id": doc_id,
                        "client_id": client_id,
                        "chunk_index": idx,
                        "content": chunk,
                        "is_approved": False,
                    }
                )

        contradictions = self._check_contradictions(doc=doc, existing_docs=existing_docs)
        return doc, contradictions

    def _check_contradictions(
        self,
        *,
        doc: KnowledgeDocumentRecord,
        existing_docs: list[KnowledgeDocumentRecord],
    ) -> list[KnowledgeContradictionRecord]:
        """Flag numeric currency conflicts across approved/active documents on overlapping topics."""
        new_prices = {p.replace(",", "") for p in _PRICE_RE.findall(doc.content_text)}
        if not new_prices:
            return []
        new_title_tokens = _tokenize(doc.title)
        found: list[KnowledgeContradictionRecord] = []
        now = datetime.now(UTC)

        for other in existing_docs:
            if other.id == doc.id or other.status not in {"approved", "draft"}:
                continue
            if other.title != doc.title and not (new_title_tokens & _tokenize(other.title)):
                continue
            other_prices = {p.replace(",", "") for p in _PRICE_RE.findall(other.content_text)}
            if other_prices and new_prices != other_prices:
                cid = str(uuid4())
                detail = (
                    f"Pricing mismatch on topic {doc.title!r}: "
                    f"v{doc.version} states {sorted(new_prices)} vs "
                    f"{other.title!r} v{other.version} states {sorted(other_prices)}."
                )
                rec = KnowledgeContradictionRecord(
                    id=cid,
                    client_id=doc.client_id,
                    doc_a_id=other.id,
                    doc_b_id=doc.id,
                    topic=doc.title,
                    detail=detail,
                    created_at=now,
                )
                self._save_contradiction(rec)
                found.append(rec)
        return found

    def _save_contradiction(self, rec: KnowledgeContradictionRecord) -> None:
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=rec.client_id) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO knowledge_contradictions (
                        id, client_id, doc_a_id, doc_b_id, topic, detail, status, created_at
                    ) VALUES (%s::uuid, %s, %s::uuid, %s::uuid, %s, %s, %s, %s)
                    """,
                    (
                        rec.id,
                        rec.client_id,
                        rec.doc_a_id,
                        rec.doc_b_id,
                        rec.topic,
                        rec.detail,
                        rec.status,
                        rec.created_at,
                    ),
                )
                conn.commit()
            return
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO knowledge_contradictions (
                        id, client_id, doc_a_id, doc_b_id, topic, detail, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rec.id,
                        rec.client_id,
                        rec.doc_a_id,
                        rec.doc_b_id,
                        rec.topic,
                        rec.detail,
                        rec.status,
                        rec.created_at.isoformat(),
                    ),
                )
                conn.commit()
            return
        self._contradictions.append(rec)

    def approve_document(
        self,
        *,
        client_id: str,
        document_id: str,
        approver_user_id: str | None = None,
        allow_flagged: bool = False,
    ) -> KnowledgeDocumentRecord | None:
        doc = self.get_document(client_id, document_id)
        if doc is None:
            return None
        if doc.injection_flags and not allow_flagged:
            raise ValueError(
                f"Document flagged for potential prompt injection ({', '.join(doc.injection_flags)}); explicit review required."
            )
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE knowledge_documents
                    SET status = 'superseded', updated_at = %s
                    WHERE client_id = %s AND title = %s AND status = 'approved' AND id <> %s::uuid
                    """,
                    (now, client_id, doc.title, document_id),
                )
                cur.execute(
                    """
                    UPDATE knowledge_chunks c
                    SET is_approved = FALSE
                    FROM knowledge_documents d
                    WHERE c.document_id = d.id AND d.client_id = %s AND d.title = %s AND d.id <> %s::uuid
                    """,
                    (client_id, doc.title, document_id),
                )
                cur.execute(
                    """
                    UPDATE knowledge_documents
                    SET status = 'approved', approved_by_user_id = %s::uuid, approved_at = %s, updated_at = %s
                    WHERE client_id = %s AND id = %s::uuid
                    RETURNING *
                    """,
                    (approver_user_id, now, now, client_id, document_id),
                )
                updated = cur.fetchone()
                cur.execute(
                    "UPDATE knowledge_chunks SET is_approved = TRUE WHERE document_id = %s::uuid",
                    (document_id,),
                )
                conn.commit()
                return self._row_to_doc(updated) if updated else None

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "UPDATE knowledge_documents SET status = 'superseded', updated_at = ? WHERE client_id = ? AND title = ? AND status = 'approved' AND id <> ?",
                    (now.isoformat(), client_id, doc.title, document_id),
                )
                conn.execute(
                    "UPDATE knowledge_chunks SET is_approved = 0 WHERE document_id IN (SELECT id FROM knowledge_documents WHERE client_id = ? AND title = ? AND id <> ?)",
                    (client_id, doc.title, document_id),
                )
                conn.execute(
                    "UPDATE knowledge_documents SET status = 'approved', approved_by_user_id = ?, approved_at = ?, updated_at = ? WHERE client_id = ? AND id = ?",
                    (approver_user_id, now.isoformat(), now.isoformat(), client_id, document_id),
                )
                conn.execute("UPDATE knowledge_chunks SET is_approved = 1 WHERE document_id = ?", (document_id,))
                conn.commit()
                r = conn.execute("SELECT * FROM knowledge_documents WHERE id = ?", (document_id,)).fetchone()
                return self._row_to_doc(r, is_sqlite=True) if r else None

        superseded_ids = set()
        for other in self._docs.values():
            if other.client_id == client_id and other.title == doc.title and other.id != doc.id and other.status == "approved":
                other.status = "superseded"
                other.updated_at = now
                superseded_ids.add(other.id)
        doc.status = "approved"
        doc.approved_by_user_id = approver_user_id
        doc.approved_at = now
        doc.updated_at = now
        for ch in self._chunks:
            if ch["document_id"] in superseded_ids:
                ch["is_approved"] = False
            elif ch["document_id"] == doc.id:
                ch["is_approved"] = True
        return doc

    def get_document(self, client_id: str, document_id: str) -> KnowledgeDocumentRecord | None:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM knowledge_documents WHERE client_id = %s AND id = %s::uuid",
                    (client_id, document_id),
                )
                r = cur.fetchone()
                return self._row_to_doc(r) if r else None
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                r = conn.execute(
                    "SELECT * FROM knowledge_documents WHERE client_id = ? AND id = ?",
                    (client_id, document_id),
                ).fetchone()
                return self._row_to_doc(r, is_sqlite=True) if r else None
        rec = self._docs.get(document_id)
        return rec if rec and rec.client_id == client_id else None

    def list_documents(self, client_id: str, limit: int = 100) -> list[KnowledgeDocumentRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM knowledge_documents WHERE client_id = %s ORDER BY created_at DESC LIMIT %s",
                    (client_id, limit),
                )
                return [self._row_to_doc(r) for r in cur.fetchall()]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM knowledge_documents WHERE client_id = ? ORDER BY created_at DESC LIMIT ?",
                    (client_id, limit),
                ).fetchall()
                return [self._row_to_doc(r, is_sqlite=True) for r in rows]
        items = [d for d in self._docs.values() if d.client_id == client_id]
        return sorted(items, key=lambda d: d.created_at, reverse=True)[:limit]

    def list_contradictions(self, client_id: str) -> list[KnowledgeContradictionRecord]:
        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    "SELECT * FROM knowledge_contradictions WHERE client_id = %s ORDER BY created_at DESC LIMIT 100",
                    (client_id,),
                )
                return [
                    KnowledgeContradictionRecord(
                        id=str(r["id"]),
                        client_id=r["client_id"],
                        doc_a_id=str(r["doc_a_id"]),
                        doc_b_id=str(r["doc_b_id"]),
                        topic=r["topic"],
                        detail=r["detail"],
                        status=r["status"],
                        created_at=_parse_dt(r["created_at"]),
                    )
                    for r in cur.fetchall()
                ]
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                rows = conn.execute(
                    "SELECT * FROM knowledge_contradictions WHERE client_id = ? ORDER BY created_at DESC LIMIT 100",
                    (client_id,),
                ).fetchall()
                return [
                    KnowledgeContradictionRecord(
                        id=r["id"],
                        client_id=r["client_id"],
                        doc_a_id=r["doc_a_id"],
                        doc_b_id=r["doc_b_id"],
                        topic=r["topic"],
                        detail=r["detail"],
                        status=r["status"],
                        created_at=_parse_dt(r["created_at"]),
                    )
                    for r in rows
                ]
        return [c for c in self._contradictions if c.client_id == client_id]

    def retrieve_approved(
        self,
        client_id: str,
        query: str,
        *,
        limit: int = 5,
        actor_type: str = "agent",
        now: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Retrieve only active, approved, non-expired evidence chunks and record usage audit."""
        ref_now = now or datetime.now(UTC)
        q_tokens = _tokenize(query)
        rows: list[dict[str, Any]] = []

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    SELECT c.id AS chunk_id, c.content, d.id AS document_id, d.title,
                           d.version, d.source_type, d.source_ref, d.effective_from
                    FROM knowledge_chunks c
                    JOIN knowledge_documents d ON d.id = c.document_id
                    WHERE c.client_id = %s
                      AND c.is_approved = TRUE
                      AND d.status = 'approved'
                      AND d.effective_from <= %s
                      AND (d.expires_at IS NULL OR d.expires_at > %s)
                    """,
                    (client_id, ref_now, ref_now),
                )
                rows = [dict(r) for r in cur.fetchall()]
        elif self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                raw_rows = conn.execute(
                    """
                    SELECT c.id AS chunk_id, c.content, d.id AS document_id, d.title,
                           d.version, d.source_type, d.source_ref, d.effective_from, d.expires_at
                    FROM knowledge_chunks c
                    JOIN knowledge_documents d ON d.id = c.document_id
                    WHERE c.client_id = ? AND c.is_approved = 1 AND d.status = 'approved'
                    """,
                    (client_id,),
                ).fetchall()
                for r in raw_rows:
                    if _parse_dt(r["effective_from"]) <= ref_now and (
                        r["expires_at"] is None or _parse_dt(r["expires_at"]) > ref_now
                    ):
                        rows.append(dict(r))
        else:
            for ch in self._chunks:
                if ch["client_id"] != client_id or not ch["is_approved"]:
                    continue
                doc = self._docs.get(ch["document_id"])
                if (
                    doc
                    and doc.status == "approved"
                    and doc.effective_from <= ref_now
                    and (doc.expires_at is None or doc.expires_at > ref_now)
                ):
                    rows.append(
                        {
                            "chunk_id": ch["id"],
                            "content": ch["content"],
                            "document_id": doc.id,
                            "title": doc.title,
                            "version": doc.version,
                            "source_type": doc.source_type,
                            "source_ref": doc.source_ref,
                            "effective_from": doc.effective_from,
                        }
                    )

        scored: list[dict[str, Any]] = []
        for r in rows:
            doc_tokens = _tokenize(f"{r['title']} {r['content']}")
            overlap = len(q_tokens & doc_tokens)
            if overlap <= 0:
                continue
            scored.append(
                {
                    "document_id": str(r["document_id"]),
                    "chunk_id": str(r["chunk_id"]),
                    "title": r["title"],
                    "version": int(r["version"]),
                    "source_type": r["source_type"],
                    "source_ref": r["source_ref"],
                    "score": overlap,
                    "excerpt": r["content"],
                }
            )
        scored.sort(key=lambda item: (-item["score"], -item["version"]))
        results = scored[:limit]
        self._record_usage_audit(
            client_id=client_id,
            query_text=query,
            matched_doc_ids=sorted({item["document_id"] for item in results}),
            actor_type=actor_type,
            now=ref_now,
        )
        return results

    def _record_usage_audit(
        self,
        *,
        client_id: str,
        query_text: str,
        matched_doc_ids: list[str],
        actor_type: str,
        now: datetime,
    ) -> None:
        aid = str(uuid4())
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn, conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO knowledge_usage_audit (
                        id, client_id, query_text, matched_doc_ids, actor_type, created_at
                    ) VALUES (%s::uuid, %s, %s, %s::jsonb, %s, %s)
                    """,
                    (aid, client_id, query_text[:500], json.dumps(matched_doc_ids), actor_type, now),
                )
                conn.commit()
            return
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO knowledge_usage_audit (
                        id, client_id, query_text, matched_doc_ids_json, actor_type, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (aid, client_id, query_text[:500], json.dumps(matched_doc_ids), actor_type, now.isoformat()),
                )
                conn.commit()
            return
        self._usage_audit.append(
            {
                "id": aid,
                "client_id": client_id,
                "query_text": query_text[:500],
                "matched_doc_ids": matched_doc_ids,
                "actor_type": actor_type,
                "created_at": now.isoformat(),
            }
        )

    def update_document(
        self,
        client_id: str,
        document_id: str,
        *,
        title: str | None = None,
        content_text: str | None = None,
        source_type: str | None = None,
    ) -> KnowledgeDocumentRecord | None:
        existing = self.get_document(client_id, document_id)
        if existing is None:
            return None
        new_title = title.strip() if title is not None else existing.title
        new_type = source_type if source_type is not None else existing.source_type
        raw_content = content_text if content_text is not None else existing.content_text
        flags = detect_prompt_injection_signals(raw_content)
        sanitized = sanitize_untrusted_text(raw_content)
        digest = hashlib.sha256(sanitized.encode("utf-8")).hexdigest()
        chunks = chunk_text(sanitized)
        now = datetime.now(UTC)

        if self.is_postgres_enabled:
            with (
                pg_connection(self._database_url, row_factory=dict_row, tenant_id=client_id) as conn,
                conn.cursor() as cur,
            ):
                cur.execute(
                    """
                    UPDATE knowledge_documents
                    SET title = %s, source_type = %s, content_text = %s,
                        content_sha256 = %s, injection_flags = %s::jsonb,
                        status = 'draft', approved_by_user_id = NULL, approved_at = NULL,
                        updated_at = %s
                    WHERE client_id = %s AND id = %s::uuid
                    RETURNING *
                    """,
                    (new_title, new_type, sanitized, digest, json.dumps(flags), now, client_id, document_id),
                )
                row = cur.fetchone()
                cur.execute("DELETE FROM knowledge_chunks WHERE document_id = %s::uuid", (document_id,))
                for idx, ch in enumerate(chunks):
                    cur.execute(
                        """
                        INSERT INTO knowledge_chunks (id, document_id, client_id, chunk_index, content, is_approved, created_at)
                        VALUES (%s::uuid, %s::uuid, %s, %s, %s, FALSE, %s)
                        """,
                        (str(uuid4()), document_id, client_id, idx, ch, now),
                    )
                conn.commit()
                return self._row_to_doc(row) if row else None

        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    """
                    UPDATE knowledge_documents
                    SET title = ?, source_type = ?, content_text = ?,
                        content_sha256 = ?, injection_flags_json = ?,
                        status = 'draft', approved_by_user_id = NULL, approved_at = NULL,
                        updated_at = ?
                    WHERE client_id = ? AND id = ?
                    """,
                    (new_title, new_type, sanitized, digest, json.dumps(flags), now.isoformat(), client_id, document_id),
                )
                conn.execute("DELETE FROM knowledge_chunks WHERE document_id = ?", (document_id,))
                for idx, ch in enumerate(chunks):
                    conn.execute(
                        """
                        INSERT INTO knowledge_chunks (id, document_id, client_id, chunk_index, content, is_approved, created_at)
                        VALUES (?, ?, ?, ?, ?, 0, ?)
                        """,
                        (str(uuid4()), document_id, client_id, idx, ch, now.isoformat()),
                    )
                conn.commit()
            return self.get_document(client_id, document_id)

        existing.title = new_title
        existing.source_type = new_type
        existing.content_text = sanitized
        existing.content_sha256 = digest
        existing.injection_flags = flags
        existing.status = "draft"
        existing.approved_by_user_id = None
        existing.approved_at = None
        existing.updated_at = now
        self._chunks = [c for c in self._chunks if c["document_id"] != document_id]
        for idx, ch in enumerate(chunks):
            self._chunks.append(
                {
                    "id": str(uuid4()),
                    "document_id": document_id,
                    "client_id": client_id,
                    "chunk_index": idx,
                    "content": ch,
                    "is_approved": False,
                }
            )
        return existing

    def delete_document(self, client_id: str, document_id: str) -> bool:
        if self.is_postgres_enabled:
            with pg_connection(self._database_url, tenant_id=client_id) as conn, conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM knowledge_chunks WHERE client_id = %s AND document_id = %s::uuid",
                    (client_id, document_id),
                )
                cur.execute(
                    "DELETE FROM knowledge_documents WHERE client_id = %s AND id = %s::uuid",
                    (client_id, document_id),
                )
                deleted = (cur.rowcount or 0) > 0
                conn.commit()
                return deleted
        if self.is_sqlite_enabled:
            with self._sqlite_conn() as conn:
                conn.execute(
                    "DELETE FROM knowledge_chunks WHERE client_id = ? AND document_id = ?",
                    (client_id, document_id),
                )
                cur = conn.execute(
                    "DELETE FROM knowledge_documents WHERE client_id = ? AND id = ?",
                    (client_id, document_id),
                )
                conn.commit()
                return cur.rowcount > 0
        if document_id in self._docs and self._docs[document_id].client_id == client_id:
            del self._docs[document_id]
            self._chunks = [c for c in self._chunks if c["document_id"] != document_id]
            return True
        return False
