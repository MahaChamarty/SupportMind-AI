"""SQLite persistence for application metadata, tickets, sessions, and verified KB.

Note: SQLite strictly stores application state, customer profiles, conversation
transcripts, support tickets, verified product KB, and memory audit logs.
SQLite MUST NOT replace Hindsight as the agent's long-term conversational memory.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

logger = logging.getLogger("supportmind.database")


def utc_now_iso() -> str:
    """Return an ISO-8601 UTC timestamp string."""
    return datetime.now(timezone.utc).isoformat()


class DatabaseError(RuntimeError):
    """Raised when a SQLite operation fails."""


class Database:
    """Thread-safe SQLite manager for SupportMind AI."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._lock = threading.RLock()
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a transactional SQLite connection."""
        with self._lock:
            conn: Optional[sqlite3.Connection] = None
            try:
                conn = sqlite3.connect(self.db_path, check_same_thread=False)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA foreign_keys = ON;")
                yield conn
                conn.commit()
            except sqlite3.Error as exc:
                if conn is not None:
                    conn.rollback()
                logger.error("SQLite error: %s", exc)
                raise DatabaseError(f"Database operation failed: {exc}") from exc
            finally:
                if conn is not None:
                    conn.close()

    def initialize(self) -> None:
        """Create required SQLite tables if they do not exist."""
        schema_sql = """
        CREATE TABLE IF NOT EXISTS customers (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            company TEXT NOT NULL DEFAULT '',
            plan_tier TEXT NOT NULL DEFAULT 'Standard',
            product_name TEXT NOT NULL DEFAULT 'CloudDesk CRM',
            is_demo INTEGER NOT NULL DEFAULT 1,
            bank_id TEXT NOT NULL UNIQUE,
            demo_scenario_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            title TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            issue_summary TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS messages (
            id TEXT PRIMARY KEY,
            conversation_id TEXT NOT NULL,
            customer_id TEXT NOT NULL,
            role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            recalled_memories_json TEXT NOT NULL DEFAULT '[]',
            recall_status TEXT NOT NULL DEFAULT 'not_applicable',
            retain_status TEXT NOT NULL DEFAULT 'not_applicable',
            metadata_json TEXT NOT NULL DEFAULT '{}',
            created_at TEXT NOT NULL,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
            FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS support_tickets (
            id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            conversation_id TEXT NOT NULL,
            subject TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'open',
            resolution_notes TEXT NOT NULL DEFAULT '',
            confirmed_by_customer INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE,
            FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS knowledge_base (
            id TEXT PRIMARY KEY,
            product_name TEXT NOT NULL,
            category TEXT NOT NULL,
            title TEXT NOT NULL,
            symptoms TEXT NOT NULL,
            verified_steps_json TEXT NOT NULL,
            escalation_criteria TEXT NOT NULL,
            policy_notes TEXT NOT NULL,
            source_label TEXT NOT NULL DEFAULT 'Verified CloudDesk CRM Knowledge Base'
        );

        CREATE TABLE IF NOT EXISTS memory_events (
            id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            conversation_id TEXT,
            operation TEXT NOT NULL,
            status TEXT NOT NULL,
            summary TEXT NOT NULL,
            item_count INTEGER NOT NULL DEFAULT 0,
            is_seeded_demo INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_conversations_customer
            ON conversations(customer_id, updated_at DESC);
        CREATE INDEX IF NOT EXISTS idx_messages_conversation
            ON messages(conversation_id, created_at ASC);
        CREATE INDEX IF NOT EXISTS idx_tickets_customer
            ON support_tickets(customer_id, updated_at DESC);
        CREATE INDEX IF NOT EXISTS idx_memory_events_customer
            ON memory_events(customer_id, created_at DESC);
        """
        with self.connection() as conn:
            conn.executescript(schema_sql)

    # ------------------------------------------------------------------
    # Customer operations
    # ------------------------------------------------------------------
    def upsert_customer(
        self,
        customer_id: str,
        name: str,
        email: str,
        company: str,
        plan_tier: str,
        product_name: str,
        is_demo: bool,
        bank_id: str,
        demo_scenario: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        now = utc_now_iso()
        scenario_str = json.dumps(demo_scenario or {})
        with self.connection() as conn:
            existing = conn.execute(
                "SELECT id FROM customers WHERE id = ?", (customer_id,)
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE customers
                    SET name = ?, email = ?, company = ?, plan_tier = ?,
                        product_name = ?, is_demo = ?, bank_id = ?,
                        demo_scenario_json = ?
                    WHERE id = ?
                    """,
                    (
                        name,
                        email,
                        company,
                        plan_tier,
                        product_name,
                        1 if is_demo else 0,
                        bank_id,
                        scenario_str,
                        customer_id,
                    ),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO customers (
                        id, name, email, company, plan_tier, product_name,
                        is_demo, bank_id, demo_scenario_json, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        customer_id,
                        name,
                        email,
                        company,
                        plan_tier,
                        product_name,
                        1 if is_demo else 0,
                        bank_id,
                        scenario_str,
                        now,
                    ),
                )
            row = conn.execute(
                "SELECT * FROM customers WHERE id = ?", (customer_id,)
            ).fetchone()
            return self._row_to_customer(row)

    def get_customer(self, customer_id: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM customers WHERE id = ?", (customer_id,)
            ).fetchone()
            return self._row_to_customer(row) if row else None

    def list_customers(self) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM customers ORDER BY is_demo DESC, created_at ASC"
            ).fetchall()
            return [self._row_to_customer(r) for r in rows]

    @staticmethod
    def _row_to_customer(row: sqlite3.Row) -> Dict[str, Any]:
        data = dict(row)
        data["is_demo"] = bool(data["is_demo"])
        try:
            data["demo_scenario"] = json.loads(data.pop("demo_scenario_json") or "{}")
        except json.JSONDecodeError:
            data["demo_scenario"] = {}
        return data

    # ------------------------------------------------------------------
    # Conversation & message operations
    # ------------------------------------------------------------------
    def create_conversation(
        self, customer_id: str, title: str = "New Support Conversation"
    ) -> Dict[str, Any]:
        conv_id = f"conv_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self.connection() as conn:
            customer = conn.execute(
                "SELECT id FROM customers WHERE id = ?", (customer_id,)
            ).fetchone()
            if not customer:
                raise DatabaseError(f"Customer '{customer_id}' does not exist.")
            conn.execute(
                """
                INSERT INTO conversations (
                    id, customer_id, title, status, issue_summary, created_at, updated_at
                ) VALUES (?, ?, ?, 'open', '', ?, ?)
                """,
                (conv_id, customer_id, title, now, now),
            )
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conv_id,)
            ).fetchone()
            return dict(row)

    def get_conversation(self, conversation_id: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            return dict(row) if row else None

    def list_conversations(self, customer_id: str) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT c.*,
                       (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count
                FROM conversations c
                WHERE c.customer_id = ?
                ORDER BY c.updated_at DESC, c.rowid DESC
                """,
                (customer_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def update_conversation(
        self,
        conversation_id: str,
        title: Optional[str] = None,
        status: Optional[str] = None,
        issue_summary: Optional[str] = None,
    ) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM conversations WHERE id = ?", (conversation_id,)
            ).fetchone()
            if not row:
                raise DatabaseError(f"Conversation '{conversation_id}' not found.")
            conn.execute(
                """
                UPDATE conversations
                SET title = ?, status = ?, issue_summary = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    title if title is not None else row["title"],
                    status if status is not None else row["status"],
                    issue_summary if issue_summary is not None else row["issue_summary"],
                    now,
                    conversation_id,
                ),
            )

    def delete_customer_conversations(self, customer_id: str) -> int:
        """Delete local SQLite conversation transcripts for a customer.

        Does NOT touch persistent Hindsight memory.
        """
        with self.connection() as conn:
            cur = conn.execute(
                "DELETE FROM conversations WHERE customer_id = ?", (customer_id,)
            )
            return cur.rowcount

    def add_message(
        self,
        conversation_id: str,
        customer_id: str,
        role: str,
        content: str,
        recalled_memories: Optional[List[Dict[str, Any]]] = None,
        recall_status: str = "not_applicable",
        retain_status: str = "not_applicable",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        msg_id = f"msg_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO messages (
                    id, conversation_id, customer_id, role, content,
                    recalled_memories_json, recall_status, retain_status,
                    metadata_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg_id,
                    conversation_id,
                    customer_id,
                    role,
                    content,
                    json.dumps(recalled_memories or []),
                    recall_status,
                    retain_status,
                    json.dumps(metadata or {}),
                    now,
                ),
            )
            conn.execute(
                "UPDATE conversations SET updated_at = ? WHERE id = ?",
                (now, conversation_id),
            )
            row = conn.execute(
                "SELECT * FROM messages WHERE id = ?", (msg_id,)
            ).fetchone()
            return self._row_to_message(row)

    def get_messages(self, conversation_id: str) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM messages
                WHERE conversation_id = ?
                ORDER BY created_at ASC, rowid ASC
                """,
                (conversation_id,),
            ).fetchall()
            return [self._row_to_message(r) for r in rows]

    @staticmethod
    def _row_to_message(row: sqlite3.Row) -> Dict[str, Any]:
        data = dict(row)
        try:
            data["recalled_memories"] = json.loads(
                data.pop("recalled_memories_json") or "[]"
            )
        except json.JSONDecodeError:
            data["recalled_memories"] = []
        try:
            data["metadata"] = json.loads(data.pop("metadata_json") or "{}")
        except json.JSONDecodeError:
            data["metadata"] = {}
        return data

    # ------------------------------------------------------------------
    # Support tickets
    # ------------------------------------------------------------------
    def upsert_ticket_for_conversation(
        self,
        customer_id: str,
        conversation_id: str,
        subject: str,
        status: str = "open",
        resolution_notes: str = "",
        confirmed_by_customer: bool = False,
    ) -> Dict[str, Any]:
        now = utc_now_iso()
        with self.connection() as conn:
            existing = conn.execute(
                "SELECT * FROM support_tickets WHERE conversation_id = ?",
                (conversation_id,),
            ).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE support_tickets
                    SET subject = ?, status = ?, resolution_notes = ?,
                        confirmed_by_customer = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        subject or existing["subject"],
                        status,
                        resolution_notes or existing["resolution_notes"],
                        1 if confirmed_by_customer else existing["confirmed_by_customer"],
                        now,
                        existing["id"],
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM support_tickets WHERE id = ?", (existing["id"],)
                ).fetchone()
            else:
                ticket_id = f"TKT-{uuid.uuid4().hex[:6].upper()}"
                conn.execute(
                    """
                    INSERT INTO support_tickets (
                        id, customer_id, conversation_id, subject, status,
                        resolution_notes, confirmed_by_customer, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ticket_id,
                        customer_id,
                        conversation_id,
                        subject,
                        status,
                        resolution_notes,
                        1 if confirmed_by_customer else 0,
                        now,
                        now,
                    ),
                )
                row = conn.execute(
                    "SELECT * FROM support_tickets WHERE id = ?", (ticket_id,)
                ).fetchone()
            result = dict(row)
            result["confirmed_by_customer"] = bool(result["confirmed_by_customer"])
            return result

    def list_tickets(self, customer_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            if customer_id:
                rows = conn.execute(
                    "SELECT * FROM support_tickets WHERE customer_id = ? ORDER BY updated_at DESC",
                    (customer_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM support_tickets ORDER BY updated_at DESC"
                ).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["confirmed_by_customer"] = bool(item["confirmed_by_customer"])
                results.append(item)
            return results

    # ------------------------------------------------------------------
    # Knowledge base
    # ------------------------------------------------------------------
    def upsert_kb_article(
        self,
        article_id: str,
        product_name: str,
        category: str,
        title: str,
        symptoms: str,
        verified_steps: List[str],
        escalation_criteria: str,
        policy_notes: str,
        source_label: str = "Verified CloudDesk CRM Knowledge Base",
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO knowledge_base (
                    id, product_name, category, title, symptoms,
                    verified_steps_json, escalation_criteria, policy_notes, source_label
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    product_name = excluded.product_name,
                    category = excluded.category,
                    title = excluded.title,
                    symptoms = excluded.symptoms,
                    verified_steps_json = excluded.verified_steps_json,
                    escalation_criteria = excluded.escalation_criteria,
                    policy_notes = excluded.policy_notes,
                    source_label = excluded.source_label
                """,
                (
                    article_id,
                    product_name,
                    category,
                    title,
                    symptoms,
                    json.dumps(verified_steps),
                    escalation_criteria,
                    policy_notes,
                    source_label,
                ),
            )

    def list_kb_articles(self, product_name: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            if product_name:
                rows = conn.execute(
                    "SELECT * FROM knowledge_base WHERE product_name = ? ORDER BY category, title",
                    (product_name,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM knowledge_base ORDER BY product_name, category, title"
                ).fetchall()
            articles = []
            for r in rows:
                d = dict(r)
                try:
                    d["verified_steps"] = json.loads(d.pop("verified_steps_json") or "[]")
                except json.JSONDecodeError:
                    d["verified_steps"] = []
                articles.append(d)
            return articles

    # ------------------------------------------------------------------
    # Memory audit events
    # ------------------------------------------------------------------
    def log_memory_event(
        self,
        customer_id: str,
        operation: str,
        status: str,
        summary: str,
        conversation_id: Optional[str] = None,
        item_count: int = 0,
        is_seeded_demo: bool = False,
    ) -> Dict[str, Any]:
        event_id = f"mem_{uuid.uuid4().hex[:12]}"
        now = utc_now_iso()
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO memory_events (
                    id, customer_id, conversation_id, operation, status,
                    summary, item_count, is_seeded_demo, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    customer_id,
                    conversation_id,
                    operation,
                    status,
                    summary,
                    item_count,
                    1 if is_seeded_demo else 0,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM memory_events WHERE id = ?", (event_id,)
            ).fetchone()
            item = dict(row)
            item["is_seeded_demo"] = bool(item["is_seeded_demo"])
            return item

    def list_memory_events(
        self, customer_id: Optional[str] = None, limit: int = 100
    ) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            if customer_id:
                rows = conn.execute(
                    """
                    SELECT * FROM memory_events
                    WHERE customer_id = ?
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (customer_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM memory_events
                    ORDER BY created_at DESC, rowid DESC
                    LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            items = []
            for r in rows:
                d = dict(r)
                d["is_seeded_demo"] = bool(d["is_seeded_demo"])
                items.append(d)
            return items

    # ------------------------------------------------------------------
    # Dashboard aggregate metrics (strictly factual counts from SQLite)
    # ------------------------------------------------------------------
    def get_dashboard_metrics(self) -> Dict[str, Any]:
        with self.connection() as conn:
            total_customers = conn.execute(
                "SELECT COUNT(*) FROM customers"
            ).fetchone()[0]
            demo_customers = conn.execute(
                "SELECT COUNT(*) FROM customers WHERE is_demo = 1"
            ).fetchone()[0]
            total_conversations = conn.execute(
                "SELECT COUNT(*) FROM conversations"
            ).fetchone()[0]
            total_user_interactions = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE role = 'user'"
            ).fetchone()[0]
            returning_customers = conn.execute(
                """
                SELECT COUNT(*) FROM (
                    SELECT customer_id
                    FROM conversations
                    GROUP BY customer_id
                    HAVING COUNT(*) > 1
                )
                """
            ).fetchone()[0]
            successful_retains = conn.execute(
                """
                SELECT COUNT(*) FROM memory_events
                WHERE operation = 'retain' AND status = 'success'
                """
            ).fetchone()[0]
            successful_recalls = conn.execute(
                """
                SELECT COUNT(*) FROM memory_events
                WHERE operation = 'recall' AND status = 'success'
                """
            ).fetchone()[0]
            return {
                "total_customers": total_customers,
                "demo_customers": demo_customers,
                "total_conversations": total_conversations,
                "total_user_interactions": total_user_interactions,
                "returning_customers": returning_customers,
                "successful_retains": successful_retains,
                "successful_recalls": successful_recalls,
            }
