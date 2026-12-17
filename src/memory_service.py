"""High-level memory workflow orchestrator backed by Hindsight."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.database import Database
from src.hindsight_service import (
    HindsightService,
    RecalledMemoryItem,
    RecallResultBundle,
    ReflectResultBundle,
    RetainResultBundle,
)

# Simple non-fabricating extractors for categorizing *actual* recalled Hindsight items
_ISSUE_KEYWORDS = (
    "issue",
    "problem",
    "error",
    "stopped",
    "slow",
    "duplicate",
    "failing",
    "broken",
    "sync",
    "latency",
    "bug",
)
_RESOLUTION_KEYWORDS = (
    "resolved",
    "resolution",
    "fixed",
    "confirmed",
    "worked",
    "reconnected",
    "merged",
    "cleared",
    "oauth",
    "deduplication",
)
_PREFERENCE_KEYWORDS = (
    "prefer",
    "preference",
    "wants",
    "short",
    "direct",
    "detailed",
    "step-by-step",
    "concise",
    "technical",
    "style",
    "format",
)
_ENVIRONMENT_KEYWORDS = (
    "clouddesk",
    "crm",
    "workspace",
    "browser",
    "oauth",
    "csv",
    "import",
    "inbox",
    "email integration",
    "dashboard",
    "enterprise",
    "growth",
    "business",
)
_FOLLOWUP_KEYWORDS = (
    "follow-up",
    "follow up",
    "followup",
    "committed",
    "commitment",
    "escalat",
    "next step",
    "pending",
    "awaiting",
)

# Patterns to avoid storing accidental secrets in Hindsight
_SECRET_PATTERNS = [
    re.compile(r"gsk_[A-Za-z0-9]{12,}"),
    re.compile(r"sk-[A-Za-z0-9\-_]{16,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9\-_.]{16,}", re.IGNORECASE),
]


def sanitize_for_memory(text: str) -> str:
    """Redact potential API tokens or bearer secrets before retaining text."""
    cleaned = text.strip()
    for pattern in _SECRET_PATTERNS:
        cleaned = pattern.sub("[REDACTED_CREDENTIAL]", cleaned)
    return cleaned


def extract_explicit_preference(user_message: str) -> Optional[str]:
    """Extract communication preference ONLY if explicitly stated by the customer."""
    lower = user_message.lower()
    cues = [
        "prefer",
        "keep it short",
        "keep troubleshooting steps short",
        "short and direct",
        "step-by-step",
        "step by step",
        "detailed explanation",
        "concise",
        "technical detail",
        "brief",
        "no fluff",
    ]
    if any(cue in lower for cue in cues):
        # Return the exact customer sentence(s) containing the preference cue
        sentences = re.split(r"(?<=[.!?])\s+", user_message.strip())
        matched = [s.strip() for s in sentences if any(c in s.lower() for c in cues)]
        if matched:
            return " ".join(matched)
    return None


@dataclass
class CategorizedMemories:
    """Categorized view of actual memories returned by Hindsight."""

    previous_issues: List[RecalledMemoryItem] = field(default_factory=list)
    previous_resolutions: List[RecalledMemoryItem] = field(default_factory=list)
    customer_preferences: List[RecalledMemoryItem] = field(default_factory=list)
    environment_context: List[RecalledMemoryItem] = field(default_factory=list)
    commitments_and_followups: List[RecalledMemoryItem] = field(default_factory=list)
    other_memories: List[RecalledMemoryItem] = field(default_factory=list)

    @staticmethod
    def from_items(items: List[RecalledMemoryItem]) -> "CategorizedMemories":
        cat = CategorizedMemories()
        for item in items:
            lower = f"{item.text} {item.context}".lower()
            matched_any = False
            if any(k in lower for k in _PREFERENCE_KEYWORDS):
                cat.customer_preferences.append(item)
                matched_any = True
            if any(k in lower for k in _RESOLUTION_KEYWORDS):
                cat.previous_resolutions.append(item)
                matched_any = True
            if any(k in lower for k in _ISSUE_KEYWORDS):
                cat.previous_issues.append(item)
                matched_any = True
            if any(k in lower for k in _ENVIRONMENT_KEYWORDS):
                cat.environment_context.append(item)
                matched_any = True
            if any(k in lower for k in _FOLLOWUP_KEYWORDS):
                cat.commitments_and_followups.append(item)
                matched_any = True
            if not matched_any:
                cat.other_memories.append(item)
        return cat


class MemoryService:
    """Coordinates customer-scoped Hindsight recall, reflect, retain, and audit logs."""

    def __init__(self, hindsight: HindsightService, db: Database) -> None:
        self.hindsight = hindsight
        self.db = db

    def recall_for_customer(
        self,
        customer: Dict[str, Any],
        query: str,
        conversation_id: Optional[str] = None,
    ) -> RecallResultBundle:
        """Recall relevant persistent memories for the selected customer."""
        bank_id = customer["bank_id"]
        customer_id = customer["id"]

        if not self.hindsight.is_configured():
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="recall",
                status="failed",
                summary="Hindsight credentials not configured.",
                item_count=0,
            )
            return RecallResultBundle(
                status="unconfigured",
                items=[],
                bank_id=bank_id,
                query=query,
                error_message="Hindsight credentials are not configured.",
            )

        bundle = self.hindsight.recall_customer_memory(
            bank_id=bank_id,
            query=query,
            customer_id=customer_id,
        )

        if bundle.status == "retrieved":
            has_seeded = any(item.is_seeded_demo for item in bundle.items)
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="recall",
                status="success",
                summary=f"Recalled {len(bundle.items)} relevant memory unit(s) from Hindsight.",
                item_count=len(bundle.items),
                is_seeded_demo=has_seeded,
            )
        elif bundle.status == "not_found":
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="recall",
                status="empty",
                summary="No relevant past memory found in Hindsight.",
                item_count=0,
            )
        else:
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="recall",
                status="failed",
                summary=bundle.error_message or "Hindsight recall failed.",
                item_count=0,
            )

        return bundle

    def reflect_for_customer(
        self,
        customer: Dict[str, Any],
        query: str,
        conversation_id: Optional[str] = None,
    ) -> ReflectResultBundle:
        """Use Hindsight's native reflect capability to synthesize customer insights."""
        bank_id = customer["bank_id"]
        customer_id = customer["id"]
        result = self.hindsight.reflect_on_customer(
            bank_id=bank_id,
            query=query,
            context=(
                f"Customer: {customer['name']} | Product: {customer['product_name']}. "
                "Only summarize facts grounded in stored memories. "
                "Distinguish confirmed resolutions from unconfirmed troubleshooting."
            ),
        )
        if result.status == "success":
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="reflect",
                status="success",
                summary=f"Hindsight reflection synthesized from {result.based_on_count} memory fact(s).",
                item_count=result.based_on_count,
            )
        elif result.status == "empty":
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="reflect",
                status="empty",
                summary="Hindsight reflection found no prior facts to synthesize.",
                item_count=0,
            )
        else:
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="reflect",
                status="failed",
                summary=result.error_message or "Hindsight reflection failed.",
                item_count=0,
            )
        return result

    def retain_interaction(
        self,
        customer: Dict[str, Any],
        conversation_id: str,
        user_message: str,
        assistant_response: str,
        resolution_confirmed: bool = False,
        issue_summary: str = "",
    ) -> RetainResultBundle:
        """Persist high-signal support interaction details in Hindsight."""
        bank_id = customer["bank_id"]
        customer_id = customer["id"]

        if not self.hindsight.is_configured():
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="retain",
                status="failed",
                summary="Hindsight credentials not configured; interaction not retained.",
                item_count=0,
            )
            return RetainResultBundle(
                status="unconfigured",
                items_count=0,
                bank_id=bank_id,
                error_message="Hindsight credentials are not configured.",
            )

        # Ensure the stable per-customer bank exists before retaining
        ok, bank_err = self.hindsight.ensure_customer_bank(
            bank_id=bank_id,
            customer_name=customer["name"],
            product_name=customer["product_name"],
        )
        if not ok:
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="retain",
                status="failed",
                summary=f"Could not initialize Hindsight bank: {bank_err}",
                item_count=0,
            )
            return RetainResultBundle(
                status="failed",
                items_count=0,
                bank_id=bank_id,
                error_message=bank_err,
            )

        clean_user = sanitize_for_memory(user_message)
        clean_assistant = sanitize_for_memory(assistant_response)
        explicit_pref = extract_explicit_preference(clean_user)

        lines = [
            f"Customer: {customer['name']} (ID: {customer_id}, Product: {customer['product_name']})",
            f"Conversation Session: {conversation_id}",
            f"Customer Message / Issue: {clean_user}",
        ]
        if issue_summary.strip():
            lines.append(f"Issue Topic: {issue_summary.strip()}")
        if explicit_pref:
            lines.append(f"Explicit Customer Preference: {explicit_pref}")
        lines.append(
            f"Resolution Status: {'Customer confirmed resolved' if resolution_confirmed else 'Unconfirmed / troubleshooting in progress'}"
        )
        lines.append(f"Support Guidance Given: {clean_assistant[:1200]}")

        content = "\n".join(lines)
        tags = ["support_interaction", f"customer:{customer_id}", f"session:{conversation_id}"]
        if explicit_pref:
            tags.append("preference_expressed")
        if resolution_confirmed:
            tags.append("confirmed_resolution")

        result = self.hindsight.retain_customer_memory(
            bank_id=bank_id,
            content=content,
            context=f"SupportMind interaction for {customer['name']} in session {conversation_id}",
            metadata={
                "customer_id": customer_id,
                "customer_name": customer["name"],
                "product_name": customer["product_name"],
                "conversation_id": conversation_id,
                "resolution_confirmed": "true" if resolution_confirmed else "false",
                "is_seeded_demo": "false",
            },
            tags=tags,
            document_id=f"{conversation_id}-{uuid.uuid4().hex[:8]}",
        )

        if result.status == "stored":
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="retain",
                status="success",
                summary="Retained support interaction and context in Hindsight.",
                item_count=result.items_count,
                is_seeded_demo=False,
            )
        elif result.status == "pending":
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="retain",
                status="pending",
                summary="Retention accepted by Hindsight for asynchronous processing.",
                item_count=result.items_count,
                is_seeded_demo=False,
            )
        else:
            self.db.log_memory_event(
                customer_id=customer_id,
                conversation_id=conversation_id,
                operation="retain",
                status="failed",
                summary=result.error_message or "Failed to retain interaction in Hindsight.",
                item_count=0,
            )
        return result

    def seed_demo_memory_for_customer(
        self, customer: Dict[str, Any]
    ) -> RetainResultBundle:
        """Explicitly seed a labeled demonstration memory into Hindsight for a demo customer."""
        scenario = customer.get("demo_scenario") or {}
        seed_text = str(scenario.get("seed_memory_text", "")).strip()
        if not seed_text:
            return RetainResultBundle(
                status="failed",
                items_count=0,
                bank_id=customer["bank_id"],
                error_message="No demonstration scenario memory defined for this customer.",
            )

        if not self.hindsight.is_configured():
            return RetainResultBundle(
                status="unconfigured",
                items_count=0,
                bank_id=customer["bank_id"],
                error_message="Hindsight credentials are not configured.",
            )

        ok, bank_err = self.hindsight.ensure_customer_bank(
            bank_id=customer["bank_id"],
            customer_name=customer["name"],
            product_name=customer["product_name"],
        )
        if not ok:
            return RetainResultBundle(
                status="failed",
                items_count=0,
                bank_id=customer["bank_id"],
                error_message=bank_err,
            )

        result = self.hindsight.retain_customer_memory(
            bank_id=customer["bank_id"],
            content=seed_text,
            context="Seeded demonstration memory (synthetic scenario)",
            metadata={
                "customer_id": customer["id"],
                "customer_name": customer["name"],
                "product_name": customer["product_name"],
                "is_seeded_demo": "true",
                "label": "Seeded demonstration memory",
            },
            tags=["seeded_demo_memory", f"customer:{customer['id']}"],
            document_id=f"seeded-demo-{customer['id']}",
        )

        self.db.log_memory_event(
            customer_id=customer["id"],
            conversation_id=None,
            operation="seed_demo",
            status="success" if result.status == "stored" else "failed",
            summary=(
                "Seeded demonstration memory stored in Hindsight (explicitly labeled)."
                if result.status == "stored"
                else (result.error_message or "Failed to seed demonstration memory.")
            ),
            item_count=result.items_count,
            is_seeded_demo=True,
        )
        return result

    def list_bank_memories(
        self, customer: Dict[str, Any], limit: int = 50
    ) -> tuple[str, List[RecalledMemoryItem], Optional[str]]:
        """List all persisted memories stored in Hindsight for the customer."""
        return self.hindsight.list_customer_memories(
            bank_id=customer["bank_id"],
            customer_id=customer["id"],
            limit=limit,
        )
