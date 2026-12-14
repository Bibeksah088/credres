"""Knowledge Base retrieval, duplicate detection, outdated-doc awareness, and continuous learning."""

import json
import re
import sqlite3
from typing import Any, Dict, List, Optional

from agent_platform.database import utc_now

STOPWORDS = {
    "the", "a", "an", "is", "are", "was", "were", "to", "for", "of", "in", "on",
    "and", "or", "with", "we", "need", "please", "fix", "this", "not", "it", "be",
}


def tokenize(text: str) -> List[str]:
    tokens = re.findall(r"[a-z0-9_]+", (text or "").lower())
    return [t for t in tokens if len(t) > 1 and t not in STOPWORDS]


def score_overlap(query_tokens: List[str], doc_text: str, tags: Optional[List[str]] = None) -> float:
    if not query_tokens:
        return 0.0
    doc_tokens = set(tokenize(doc_text))
    tag_tokens = set(tokenize(" ".join(tags or [])))
    matches = sum(1 for qt in set(query_tokens) if qt in doc_tokens)
    tag_matches = sum(1 for qt in set(query_tokens) if qt in tag_tokens)
    denom = max(len(set(query_tokens)), 1)
    return round((matches + 0.75 * tag_matches) / denom, 3)


def search_kb(
    conn: sqlite3.Connection,
    query: str,
    kinds: Optional[List[str]] = None,
    include_inactive: bool = True,
    limit: int = 6,
) -> List[Dict[str, Any]]:
    """Search KB entries (rules, resolved bugs, docs, historical PRDs, feedback corrections)."""
    q_tokens = tokenize(query)
    sql = "SELECT * FROM kb_entries"
    params: List[Any] = []
    clauses: List[str] = []
    if kinds:
        placeholders = ",".join("?" for _ in kinds)
        clauses.append(f"kind IN ({placeholders})")
        params.extend(kinds)
    if not include_inactive:
        clauses.append("is_active = 1")
    if clauses:
        sql += " WHERE " + " AND ".join(clauses)

    rows = conn.execute(sql, params).fetchall()
    scored: List[Dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        tags = json.loads(item["tags_json"] or "[]")
        score = score_overlap(q_tokens, f"{item['title']} {item['content']}", tags)
        # Boost active feedback corrections and compliance rules
        if item["kind"] == "feedback_correction" and item["is_active"]:
            score += 0.15
        if item["kind"] == "business_rule" and item["is_active"]:
            score += 0.10
        if score > 0.12:
            scored.append(
                {
                    "id": item["id"],
                    "kind": item["kind"],
                    "title": item["title"],
                    "content": item["content"],
                    "tags": tags,
                    "source": item["source"],
                    "is_active": bool(item["is_active"]),
                    "superseded_by": item["superseded_by"],
                    "relevance": round(min(score, 1.5), 3),
                }
            )
    scored.sort(key=lambda x: (x["is_active"], x["relevance"]), reverse=True)
    return scored[:limit]


def find_duplicate_issues(
    conn: sqlite3.Connection,
    query: str,
    exclude_conversation_id: Optional[str] = None,
    threshold: float = 0.52,
) -> List[Dict[str, Any]]:
    """Detect duplicate or recurring conversations/tickets based on semantic token overlap."""
    q_tokens = tokenize(query)
    if len(q_tokens) < 2:
        return []

    rows = conn.execute(
        """
        SELECT c.id AS conversation_id, c.title, c.current_classification, c.status,
               GROUP_CONCAT(m.content, ' ') AS corpus
        FROM conversations c
        LEFT JOIN messages m ON m.conversation_id = c.id AND m.sender_role = 'user'
        GROUP BY c.id
        """
    ).fetchall()

    matches: List[Dict[str, Any]] = []
    for row in rows:
        cid = row["conversation_id"]
        if exclude_conversation_id and cid == exclude_conversation_id:
            continue
        doc_text = f"{row['title']} {row['corpus'] or ''}"
        sim = score_overlap(q_tokens, doc_text)
        # Also compute Jaccard symmetry so short queries don't false-match long unrelated issues
        d_tokens = set(tokenize(doc_text))
        q_set = set(q_tokens)
        jaccard = len(q_set & d_tokens) / max(len(q_set | d_tokens), 1)
        combined = round(0.6 * sim + 0.4 * jaccard, 3)
        if combined >= threshold:
            matches.append(
                {
                    "conversation_id": cid,
                    "title": row["title"],
                    "classification": row["current_classification"],
                    "status": row["status"],
                    "similarity": combined,
                }
            )
    matches.sort(key=lambda x: x["similarity"], reverse=True)
    return matches[:5]


def add_feedback_to_kb(
    conn: sqlite3.Connection,
    conversation_id: str,
    expected_category: Optional[str],
    correction_note: str,
    user_id: str,
) -> str:
    """Persist human feedback as an active KB correction entry for continuous learning."""
    conv = conn.execute("SELECT title, current_classification FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    title = conv["title"] if conv else conversation_id
    prev_cat = conv["current_classification"] if conv else "unknown"
    kb_id = f"KB-FB-{conversation_id[-6:]}-{int(datetime_ms())}"
    tags = tokenize(f"{title} {correction_note} {expected_category or ''}")[:8]

    conn.execute(
        """
        INSERT INTO kb_entries (id, kind, title, content, tags_json, source, is_active, superseded_by, created_at)
        VALUES (?, 'feedback_correction', ?, ?, ?, ?, 1, NULL, ?)
        """,
        (
            kb_id,
            f"Human Correction for: {title}",
            f"Previous classification '{prev_cat}' corrected to '{expected_category or prev_cat}'. Note: {correction_note}",
            json.dumps(tags),
            f"user:{user_id}",
            utc_now(),
        ),
    )
    return kb_id


def datetime_ms() -> float:
    from time import time
    return time() * 1000
