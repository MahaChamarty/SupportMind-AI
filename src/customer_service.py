"""Customer and conversation management service backed by SQLite."""

from __future__ import annotations

import re
import uuid
from typing import Any, Dict, List, Optional

from src.database import Database
from src.demo_data import load_demo_data


class CustomerService:
    """Manages customer identities, active sessions, and support tickets."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def ensure_initialized(self) -> Dict[str, int]:
        """Ensure verified KB articles are synced and demo customers exist if database is empty."""
        from src.demo_data import VERIFIED_KB_ARTICLES

        existing = self.db.list_customers()
        if not existing:
            return load_demo_data(self.db)
        # Always keep verified KB articles synced with latest anti-hallucination definitions
        for article in VERIFIED_KB_ARTICLES:
            self.db.upsert_kb_article(
                article_id=article["id"],
                product_name=article["product_name"],
                category=article["category"],
                title=article["title"],
                symptoms=article["symptoms"],
                verified_steps=article["verified_steps"],
                escalation_criteria=article["escalation_criteria"],
                policy_notes=article["policy_notes"],
            )
        return {"customers_loaded": 0, "kb_articles_loaded": len(VERIFIED_KB_ARTICLES)}

    def reload_demo_data(self) -> Dict[str, int]:
        """Explicitly load or refresh synthetic demo customer profiles and verified KB."""
        return load_demo_data(self.db)

    def create_custom_customer(
        self,
        name: str,
        email: str = "",
        company: str = "",
        product_name: str = "CloudDesk CRM",
        plan_tier: str = "Active Customer",
    ) -> Dict[str, Any]:
        """Create a non-demo active customer with a stable Hindsight memory bank ID."""
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Customer name cannot be empty.")

        slug = re.sub(r"[^a-z0-9]+", "-", clean_name.lower()).strip("-") or "user"
        suffix = uuid.uuid4().hex[:6]
        customer_id = f"cust_{slug.replace('-', '_')}_{suffix}"
        bank_id = f"supportmind-cust-{slug}-{suffix}"

        return self.db.upsert_customer(
            customer_id=customer_id,
            name=clean_name,
            email=email.strip(),
            company=company.strip(),
            plan_tier=plan_tier.strip() or "Active Customer",
            product_name=product_name.strip() or "CloudDesk CRM",
            is_demo=False,
            bank_id=bank_id,
            demo_scenario={},
        )

    def list_customers(self) -> List[Dict[str, Any]]:
        return self.db.list_customers()

    def get_customer(self, customer_id: str) -> Optional[Dict[str, Any]]:
        return self.db.get_customer(customer_id)

    def list_conversations(self, customer_id: str) -> List[Dict[str, Any]]:
        return self.db.list_conversations(customer_id)

    def get_or_create_active_conversation(
        self, customer_id: str, conversation_id: Optional[str] = None
    ) -> Dict[str, Any]:
        if conversation_id:
            conv = self.db.get_conversation(conversation_id)
            if conv and conv["customer_id"] == customer_id:
                return conv
        conversations = self.db.list_conversations(customer_id)
        if conversations:
            return conversations[0]
        return self.db.create_conversation(customer_id, title="Session 1 — Support Chat")

    def start_new_conversation(self, customer_id: str) -> Dict[str, Any]:
        existing = self.db.list_conversations(customer_id)
        session_num = len(existing) + 1
        return self.db.create_conversation(
            customer_id, title=f"Session {session_num} — Support Chat"
        )

    def reset_demo_conversations(self, customer_id: str) -> int:
        """Reset only local SQLite conversation transcripts for a demo customer.

        Does NOT delete persistent Hindsight memory.
        """
        customer = self.db.get_customer(customer_id)
        if not customer:
            raise ValueError("Customer record not found.")
        return self.db.delete_customer_conversations(customer_id)

    def get_messages(self, conversation_id: str) -> List[Dict[str, Any]]:
        return self.db.get_messages(conversation_id)

    def list_tickets(self, customer_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return self.db.list_tickets(customer_id=customer_id)

    def confirm_resolution(
        self,
        customer_id: str,
        conversation_id: str,
        resolution_notes: str,
    ) -> Dict[str, Any]:
        conv = self.db.get_conversation(conversation_id)
        if not conv or conv["customer_id"] != customer_id:
            raise ValueError("Conversation does not belong to the selected customer.")
        self.db.update_conversation(conversation_id, status="resolved")
        return self.db.upsert_ticket_for_conversation(
            customer_id=customer_id,
            conversation_id=conversation_id,
            subject=conv["title"],
            status="resolved",
            resolution_notes=resolution_notes.strip(),
            confirmed_by_customer=True,
        )

    def get_dashboard_metrics(self) -> Dict[str, Any]:
        return self.db.get_dashboard_metrics()
