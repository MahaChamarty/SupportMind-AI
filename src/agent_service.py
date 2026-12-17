"""Evidence-grounded Customer Support Agent reasoning and workflow."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from src.customer_service import CustomerService
from src.database import Database
from src.hindsight_service import RecalledMemoryItem, RecallResultBundle, ReflectResultBundle, RetainResultBundle
from src.llm_service import LLMCompletionResult, LLMService
from src.memory_service import CategorizedMemories, MemoryService, extract_explicit_preference

logger = logging.getLogger("supportmind.agent")

SYSTEM_PROMPT = """You are SupportMind AI, a senior customer support specialist for CloudDesk CRM.

CORE MANDATE:
Provide helpful, empathetic, practical customer support while maintaining STRICT factual accuracy and evidence-based grounding. Factual reliability is always more important than sounding confident.

MANDATORY EVIDENCE & ANTI-HALLUCINATION RULES:
1. DISTINGUISH INFORMATION SOURCES STRICTLY:
   - [Verified Product Knowledge Base]: Authoritative CloudDesk CRM guidance and policy boundaries.
   - [Customer-Provided Information]: Facts stated in the current conversation.
   - [Recalled Hindsight Memory]: Past interactions, preferences, or resolutions explicitly returned by Hindsight for THIS customer.
   - [General Troubleshooting Suggestions]: Clearly label any general diagnostic idea that is NOT a verified CloudDesk CRM instruction as "General troubleshooting suggestion (not CloudDesk-specific)".

2. NEVER FABRICATE PRODUCT UI, SCOPES, PASSWORDS, OR ESCALATION PROMISES:
   - NEVER invent exact CloudDesk CRM menu paths (such as "Settings > Integrations > ..."), button names, or checkbox labels that are not explicitly written in [Verified Product Knowledge Base] or provided by the customer.
   - NEVER invent OAuth scope names (such as "Mail.Read", "offline_access", etc.) or technical API endpoints.
   - NEVER ask the customer to share, paste, or disclose passwords, OAuth tokens, secrets, or API keys, and NEVER invent password-reset instructions not requested or verified.
   - NEVER promise Tier-2 / internal engineering escalations, claim that you have created an internal support ticket, or invent SLA response times, pricing, discounts, refund policies, or warranty terms.
   - NEVER claim you checked live backend telemetry or modified account settings.

3. NEVER FABRICATE CUSTOMER HISTORY OR PREFERENCES:
   - NEVER invent customer history, prior conversations, preferences, or past issues when [Recalled Hindsight Memory] says "NO RELEVANT MEMORY FOUND", "RETRIEVAL FAILED", or "HINDSIGHT NOT CONFIGURED".
   - NEVER claim a previous issue was resolved unless [Recalled Hindsight Memory] explicitly states the resolution was confirmed.

4. ACKNOWLEDGE UNCERTAINTY & RECOMMEND HUMAN SUPPORT HONESTLY:
   - If verified information is unavailable (such as billing, refunds, custom SLAs, or unresolved technical errors), state clearly: "I don't have enough verified information to confirm that" and suggest contacting human support without inventing escalation guarantees.
   - Ask concise, targeted clarifying questions when key diagnostic details are missing.

5. PERSONALIZATION & CONTINUITY (ONLY WHEN SUPPORTED BY MEMORY):
   - If [Recalled Hindsight Memory] includes explicit communication preferences (e.g., short/direct steps, detailed step-by-step walkthrough, or concise technical details), adapt your response format and depth accordingly.
   - If [Recalled Hindsight Memory] includes relevant past issues or previously confirmed resolutions for this customer, reference them clearly and avoid re-asking information already remembered.
   - If a recalled memory is tagged [Seeded demonstration memory], treat it transparently as demonstration context and never claim it came from a live production ticket unless corroborated.

6. SAFE TROUBLESHOOTING:
   - Only suggest safe, reversible, low-risk troubleshooting steps.
   - Never recommend account deletion, disabling security controls, or destructive bulk actions without clear warnings.
   - Never declare the current issue resolved unless the customer explicitly confirms it worked.
"""

_CONFIRMATION_CUES = (
    "that worked",
    "it worked",
    "fixed it",
    "is fixed",
    "resolved",
    "working now",
    "syncing again",
    "all good now",
    "issue is solved",
    "problem solved",
)


def is_resolution_confirmed_by_customer(user_message: str) -> bool:
    """Detect whether the customer explicitly confirmed that an issue is resolved."""
    lower = user_message.lower()
    # Avoid false positives on negative phrasing like "not resolved" or "still not working"
    if any(neg in lower for neg in ("not fixed", "not resolved", "didn't work", "did not work", "still broken", "not working")):
        return False
    return any(cue in lower for cue in _CONFIRMATION_CUES)


def match_kb_articles(
    kb_articles: List[Dict[str, Any]], user_message: str
) -> List[Dict[str, Any]]:
    """Select relevant verified KB articles based on symptom/title keyword overlap."""
    query_tokens = set(re.findall(r"[a-z0-9]+", user_message.lower()))
    scored: List[tuple[int, Dict[str, Any]]] = []
    for article in kb_articles:
        haystack = (
            f"{article['title']} {article['category']} {article['symptoms']} "
            f"{' '.join(article.get('verified_steps', []))}"
        ).lower()
        article_tokens = set(re.findall(r"[a-z0-9]+", haystack))
        overlap = len(query_tokens & article_tokens)
        # Boost specific domain phrases
        if "email" in query_tokens or "sync" in query_tokens or "syncing" in query_tokens or "oauth" in query_tokens:
            if article["id"] == "kb_email_oauth_sync":
                overlap += 10
        if "duplicate" in query_tokens or "duplicates" in query_tokens or "merge" in query_tokens or "csv" in query_tokens:
            if article["id"] == "kb_duplicate_records":
                overlap += 10
        if "slow" in query_tokens or "slowly" in query_tokens or "dashboard" in query_tokens or "cache" in query_tokens or "latency" in query_tokens:
            if article["id"] == "kb_dashboard_performance":
                overlap += 10
        if any(w in query_tokens for w in ("refund", "pricing", "price", "sla", "warranty", "billing", "discount")):
            if article["id"] == "kb_billing_policies_escalation":
                overlap += 12
        scored.append((overlap, article))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    relevant = [art for score, art in scored if score >= 2][:2]
    # Always include policy boundaries article so agent never invents policies
    policy_art = next(
        (a for a in kb_articles if a["id"] == "kb_billing_policies_escalation"), None
    )
    if policy_art and policy_art not in relevant:
        relevant.append(policy_art)
    return relevant


def format_kb_section(articles: List[Dict[str, Any]]) -> str:
    """Format verified KB articles for the LLM prompt."""
    if not articles:
        return "No matching verified Knowledge Base article found. Acknowledge uncertainty and escalate if needed."
    blocks: List[str] = []
    for art in articles:
        steps_text = "\n".join(f"  - {step}" for step in art.get("verified_steps", []))
        blocks.append(
            f"Article: {art['title']} ({art['source_label']})\n"
            f"Symptoms: {art['symptoms']}\n"
            f"Verified Steps:\n{steps_text}\n"
            f"Escalation Criteria: {art['escalation_criteria']}\n"
            f"Policy Boundary: {art['policy_notes']}"
        )
    return "\n\n".join(blocks)


def format_memory_section(
    recall_bundle: RecallResultBundle,
    reflect_bundle: Optional[ReflectResultBundle] = None,
) -> str:
    """Format Hindsight recall & reflect results strictly and honestly."""
    if recall_bundle.status == "unconfigured":
        return (
            "MEMORY STATUS: HINDSIGHT NOT CONFIGURED.\n"
            "Do NOT claim to remember any prior customer history or preferences."
        )
    if recall_bundle.status == "failed":
        return (
            f"MEMORY STATUS: RETRIEVAL FAILED ({recall_bundle.error_message}).\n"
            "Do NOT claim to remember any prior customer history or preferences."
        )
    if recall_bundle.status == "not_found" or not recall_bundle.items:
        return (
            "MEMORY STATUS: NO RELEVANT PAST MEMORY FOUND for this customer.\n"
            "Treat this as having no prior support context unless stated in the current conversation. "
            "Do NOT invent previous issues, resolutions, or preferences."
        )

    lines = [
        f"MEMORY STATUS: RETRIEVED {len(recall_bundle.items)} RELEVANT MEMORY ENTRY(IES) FROM HINDSIGHT "
        f"(bank_id={recall_bundle.bank_id}):"
    ]
    for idx, item in enumerate(recall_bundle.items, start=1):
        prefix = "[Seeded demonstration memory] " if item.is_seeded_demo else ""
        ts = item.mentioned_at or item.occurred_start or "timestamp-unspecified"
        lines.append(f"{idx}. ({item.memory_type} | {ts}) {prefix}{item.text}")

    if reflect_bundle and reflect_bundle.status == "success" and reflect_bundle.text:
        lines.append("")
        lines.append(
            f"[HINDSIGHT REFLECTION SYNTHESIS (based on {reflect_bundle.based_on_count} fact(s))]:\n"
            f"{reflect_bundle.text}"
        )
    return "\n".join(lines)


@dataclass
class GroundingValidationResult:
    """Result of backend anti-hallucination validation on a candidate LLM reply."""

    is_valid: bool
    violations: List[str] = field(default_factory=list)


_CREDENTIAL_ASK_RE = re.compile(
    r"\b(?:share|send|provide|paste|enter|tell me|give me)\b[^.\n]{0,50}\b(?:password|passcode|api[_\s-]?key|oauth\s*token|access\s*token|refresh\s*token|secret)\b",
    re.IGNORECASE,
)
_MENU_BREADCRUMB_RE = re.compile(
    r"\b[A-Z][A-Za-z0-9 &_-]{1,25}\s*(?:>|→)\s*[A-Z][A-Za-z0-9 &_-]{1,30}"
)
_OAUTH_SCOPE_RE = re.compile(
    r"\b(?:Mail\.Read(?:Write)?|Mail\.Send|IMAP\.AccessAsUser\.All|SMTP\.Send|offline_access|https://www\.googleapis\.com/auth/[A-Za-z0-9._/-]+)\b"
)
_UNVERIFIED_ESCALATION_RE = re.compile(
    r"\b(?:tier[-\s]?2|tier[-\s]?3|i have escalated|we have escalated|escalated your ticket|guaranteed (?:response|uptime|sla)|money-back|full refund approved|within \d+ (?:hours|business days) guaranteed)\b",
    re.IGNORECASE,
)
_PREMATURE_RESOLVED_RE = re.compile(
    r"\b(?:your issue is (?:now )?resolved|this has (?:now )?fixed (?:your|the) issue|problem is now solved)\b",
    re.IGNORECASE,
)
_UNVERIFIED_MEMORY_RE = re.compile(
    r"\b(?:from our previous conversation|as we discussed (?:earlier|previously)|last time we spoke|i remember you mentioned earlier|your previous ticket was resolved)\b",
    re.IGNORECASE,
)


def validate_response_grounding(
    response_text: str,
    matched_kb: List[Dict[str, Any]],
    recall_bundle: RecallResultBundle,
    user_message: str,
    resolution_confirmed: bool,
) -> GroundingValidationResult:
    """Validate candidate LLM response against strict anti-hallucination boundaries."""
    violations: List[str] = []
    kb_corpus = " ".join(
        f"{a.get('title', '')} {a.get('symptoms', '')} {' '.join(a.get('verified_steps', []))}"
        for a in matched_kb
    ).lower()
    user_lower = user_message.lower()
    allowed_corpus = f"{kb_corpus}\n{user_lower}"

    if _CREDENTIAL_ASK_RE.search(response_text):
        violations.append("credential_solicitation: asked customer for password, token, or API key")

    for match in _MENU_BREADCRUMB_RE.findall(response_text):
        if match.lower() not in allowed_corpus:
            violations.append(f"unverified_ui_path: '{match.strip()}' is not in verified KB")
            break

    for scope in _OAUTH_SCOPE_RE.findall(response_text):
        if scope.lower() not in allowed_corpus:
            violations.append(f"unverified_oauth_scope: '{scope}' is not in verified KB")
            break

    if _UNVERIFIED_ESCALATION_RE.search(response_text):
        violations.append("unverified_escalation_or_policy: invented Tier-2/escalation/SLA/refund promise")

    if not resolution_confirmed and _PREMATURE_RESOLVED_RE.search(response_text):
        violations.append("premature_resolution_claim: claimed issue resolved without customer confirmation")

    if recall_bundle.status != "retrieved" and _UNVERIFIED_MEMORY_RE.search(response_text):
        violations.append("unverified_memory_claim: claimed prior conversation memory when recall was empty/failed")

    return GroundingValidationResult(is_valid=(len(violations) == 0), violations=violations)


def build_safe_fallback_response(
    customer: Dict[str, Any],
    matched_kb: List[Dict[str, Any]],
    recall_bundle: RecallResultBundle,
    user_message: str,
) -> str:
    """Deterministic evidence-grounded fallback if LLM output violates safety/grounding checks."""
    parts: List[str] = []
    if recall_bundle.status == "retrieved" and recall_bundle.items:
        parts.append(
            f"Based on your persistent support history in Hindsight for {customer['product_name']}, "
            f"here is the verified guidance relevant to your request:"
        )
    else:
        parts.append(
            f"I don't have prior verified support history on file for this request, so here is "
            f"the verified guidance available for {customer['product_name']}:"
        )

    verified_lines: List[str] = []
    general_lines: List[str] = []
    for art in matched_kb:
        for step in art.get("verified_steps", []):
            if step.lower().startswith("verified"):
                verified_lines.append(f"- {step}")
            elif step.lower().startswith("general troubleshooting"):
                general_lines.append(f"- {step}")
            else:
                verified_lines.append(f"- {step}")

    if verified_lines:
        parts.append("**Verified CloudDesk CRM Guidance:**\n" + "\n".join(dict.fromkeys(verified_lines)))
    if general_lines:
        parts.append("**General Troubleshooting Suggestions (not CloudDesk-specific):**\n" + "\n".join(dict.fromkeys(general_lines)))

    parts.append(
        "**Next Steps & Boundaries:**\n"
        "- Please share any exact error message you see (without sharing passwords, tokens, or API keys).\n"
        "- If these steps do not resolve the issue, or if your question involves billing, refunds, or SLAs, "
        "I don't have enough verified information to confirm policy details—please contact a human support representative."
    )
    return "\n\n".join(parts)


@dataclass
class AgentTurnResult:
    """Complete, transparent output of one support agent turn."""

    success: bool
    user_message: str
    assistant_response: str
    error_message: Optional[str]
    recall_bundle: RecallResultBundle
    reflect_bundle: Optional[ReflectResultBundle]
    retain_bundle: Optional[RetainResultBundle]
    categorized_memories: CategorizedMemories
    matched_kb_articles: List[Dict[str, Any]]
    baseline_without_memory: Optional[str]
    influence_explanation: str
    resolution_confirmed: bool
    grounding_validation: Dict[str, Any] = field(default_factory=dict)
    usage: Dict[str, int] = field(default_factory=dict)


class SupportAgentService:
    """Orchestrates memory-powered, anti-hallucination customer support turns."""

    def __init__(
        self,
        db: Database,
        customer_service: CustomerService,
        memory_service: MemoryService,
        llm_service: LLMService,
    ) -> None:
        self.db = db
        self.customer_service = customer_service
        self.memory_service = memory_service
        self.llm_service = llm_service

    def handle_user_message(
        self,
        customer_id: str,
        conversation_id: str,
        user_message: str,
        generate_baseline_comparison: bool = True,
    ) -> AgentTurnResult:
        """Process one customer support message end-to-end with Hindsight + Groq."""
        clean_msg = (user_message or "").strip()
        if not clean_msg:
            empty_recall = RecallResultBundle(
                status="not_found",
                items=[],
                bank_id="",
                query="",
            )
            return AgentTurnResult(
                success=False,
                user_message="",
                assistant_response="",
                error_message="Please enter a support message before sending.",
                recall_bundle=empty_recall,
                reflect_bundle=None,
                retain_bundle=None,
                categorized_memories=CategorizedMemories(),
                matched_kb_articles=[],
                baseline_without_memory=None,
                influence_explanation="Message was empty; no agent turn executed.",
                resolution_confirmed=False,
            )

        customer = self.customer_service.get_customer(customer_id)
        if not customer:
            empty_recall = RecallResultBundle(
                status="failed",
                items=[],
                bank_id="",
                query=clean_msg,
                error_message="Selected customer record not found.",
            )
            return AgentTurnResult(
                success=False,
                user_message=clean_msg,
                assistant_response="",
                error_message="Selected customer record could not be found in the database.",
                recall_bundle=empty_recall,
                reflect_bundle=None,
                retain_bundle=None,
                categorized_memories=CategorizedMemories(),
                matched_kb_articles=[],
                baseline_without_memory=None,
                influence_explanation="Customer record missing.",
                resolution_confirmed=False,
            )

        conv = self.db.get_conversation(conversation_id)
        if not conv or conv["customer_id"] != customer_id:
            empty_recall = RecallResultBundle(
                status="failed",
                items=[],
                bank_id=customer["bank_id"],
                query=clean_msg,
                error_message="Conversation does not belong to the selected customer.",
            )
            return AgentTurnResult(
                success=False,
                user_message=clean_msg,
                assistant_response="",
                error_message="Active conversation mismatch. Please start a new conversation.",
                recall_bundle=empty_recall,
                reflect_bundle=None,
                retain_bundle=None,
                categorized_memories=CategorizedMemories(),
                matched_kb_articles=[],
                baseline_without_memory=None,
                influence_explanation="Conversation mismatch.",
                resolution_confirmed=False,
            )

        # Fetch prior visible messages in THIS conversation before saving the new one
        prior_messages = self.db.get_messages(conversation_id)
        history_for_prompt = [
            {"role": m["role"], "content": m["content"]}
            for m in prior_messages[-8:]
        ]

        # 1. Persist user message immediately so chat state is never lost
        self.db.add_message(
            conversation_id=conversation_id,
            customer_id=customer_id,
            role="user",
            content=clean_msg,
        )

        # Update conversation title/summary on first message if still default
        if not prior_messages:
            short_title = clean_msg[:56] + ("..." if len(clean_msg) > 56 else "")
            self.db.update_conversation(
                conversation_id,
                title=short_title,
                issue_summary=clean_msg[:200],
            )

        resolution_confirmed = is_resolution_confirmed_by_customer(clean_msg)

        # 2. Retrieve verified Knowledge Base articles
        all_kb = self.db.list_kb_articles(product_name=customer["product_name"])
        matched_kb = match_kb_articles(all_kb, clean_msg)

        # 3. RECALL from persistent Hindsight memory
        recall_bundle = self.memory_service.recall_for_customer(
            customer=customer,
            query=clean_msg,
            conversation_id=conversation_id,
        )
        categorized = CategorizedMemories.from_items(recall_bundle.items)

        # 4. REFLECT using Hindsight if relevant memories were recalled
        reflect_bundle: Optional[ReflectResultBundle] = None
        if recall_bundle.status == "retrieved" and recall_bundle.items:
            reflect_bundle = self.memory_service.reflect_for_customer(
                customer=customer,
                query=(
                    f"Given the customer's current issue: '{clean_msg}', what past issues, "
                    "confirmed resolutions, and communication preferences are relevant?"
                ),
                conversation_id=conversation_id,
            )

        # 5. Build grounded prompt and call Groq LLM
        kb_text = format_kb_section(matched_kb)
        memory_text = format_memory_section(recall_bundle, reflect_bundle)

        grounded_context = (
            f"[CUSTOMER PROFILE]\n"
            f"Name: {customer['name']}\n"
            f"Company: {customer['company'] or 'Not specified'}\n"
            f"Product: {customer['product_name']}\n"
            f"Customer Type: {'Synthetic Demo Customer' if customer['is_demo'] else 'Active Customer'}\n"
            f"Persistent Memory Bank ID: {customer['bank_id']}\n\n"
            f"[HINDSIGHT MEMORY STATUS & RECALLED MEMORIES]\n{memory_text}\n\n"
            f"[VERIFIED PRODUCT KNOWLEDGE BASE]\n{kb_text}\n\n"
            f"[CURRENT TURN INSTRUCTION]\n"
            f"Respond to the customer's latest message below using ONLY supported facts from the "
            f"current conversation, recalled Hindsight memory, and the verified knowledge base. "
            f"If the customer explicitly stated a formatting/communication preference now or in recalled memory, follow it."
        )

        llm_messages: List[Dict[str, str]] = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "system", "content": grounded_context},
            *history_for_prompt,
            {"role": "user", "content": clean_msg},
        ]

        llm_result: LLMCompletionResult = self.llm_service.generate_completion(
            messages=llm_messages
        )

        if not llm_result.success:
            err_msg = llm_result.error_message or "Failed to generate AI response."
            self.db.add_message(
                conversation_id=conversation_id,
                customer_id=customer_id,
                role="assistant",
                content=f"[Agent Error] {err_msg}",
                recalled_memories=[item.to_dict() for item in recall_bundle.items],
                recall_status=recall_bundle.status,
                retain_status="skipped",
                metadata={"error": err_msg},
            )
            return AgentTurnResult(
                success=False,
                user_message=clean_msg,
                assistant_response="",
                error_message=err_msg,
                recall_bundle=recall_bundle,
                reflect_bundle=reflect_bundle,
                retain_bundle=None,
                categorized_memories=categorized,
                matched_kb_articles=matched_kb,
                baseline_without_memory=None,
                influence_explanation=self._build_influence_explanation(
                    recall_bundle, categorized, reflect_bundle, clean_msg
                ),
                resolution_confirmed=resolution_confirmed,
            )

        assistant_text = llm_result.content

        # 5b. Backend anti-hallucination validation + bounded correction / safe fallback
        validation = validate_response_grounding(
            response_text=assistant_text,
            matched_kb=matched_kb,
            recall_bundle=recall_bundle,
            user_message=clean_msg,
            resolution_confirmed=resolution_confirmed,
        )
        grounding_status = "passed"
        recorded_violations = list(validation.violations)
        if not validation.is_valid:
            logger.warning("Grounding validator flagged response: %s", validation.violations)
            correction_prompt = (
                "Your previous draft violated strict grounding rules:\n"
                + "\n".join(f"- {v}" for v in validation.violations)
                + "\n\nRewrite the response strictly following these rules:\n"
                "1. Do NOT invent CloudDesk menu paths (> breadcrumbs), button labels, or OAuth scope names.\n"
                "2. Do NOT ask for passwords, tokens, or API keys.\n"
                "3. Do NOT promise Tier-2 support, automated escalations, SLAs, or refunds.\n"
                "4. Clearly separate Verified CloudDesk CRM guidance from General troubleshooting suggestions.\n"
                "5. Do NOT claim prior memory unless explicitly shown in [HINDSIGHT MEMORY STATUS & RECALLED MEMORIES]."
            )
            retry_res = self.llm_service.generate_completion(
                messages=[
                    *llm_messages,
                    {"role": "assistant", "content": assistant_text},
                    {"role": "user", "content": correction_prompt},
                ],
                temperature=0.0,
            )
            if retry_res.success:
                recheck = validate_response_grounding(
                    response_text=retry_res.content,
                    matched_kb=matched_kb,
                    recall_bundle=recall_bundle,
                    user_message=clean_msg,
                    resolution_confirmed=resolution_confirmed,
                )
                if recheck.is_valid:
                    assistant_text = retry_res.content
                    grounding_status = "corrected"
                else:
                    recorded_violations = recheck.violations
                    assistant_text = build_safe_fallback_response(
                        customer=customer,
                        matched_kb=matched_kb,
                        recall_bundle=recall_bundle,
                        user_message=clean_msg,
                    )
                    grounding_status = "fallback_applied"
            else:
                assistant_text = build_safe_fallback_response(
                    customer=customer,
                    matched_kb=matched_kb,
                    recall_bundle=recall_bundle,
                    user_message=clean_msg,
                )
                grounding_status = "fallback_applied"

        grounding_info = {
            "status": grounding_status,
            "violations": recorded_violations,
        }

        # 6. Optional real baseline comparison ("Without remembered context") when memory was recalled
        baseline_text: Optional[str] = None
        if (
            generate_baseline_comparison
            and recall_bundle.status == "retrieved"
            and recall_bundle.items
        ):
            baseline_context = (
                f"[CUSTOMER PROFILE]\n"
                f"Name: {customer['name']}\n"
                f"Product: {customer['product_name']}\n\n"
                f"[HINDSIGHT MEMORY STATUS & RECALLED MEMORIES]\n"
                f"MEMORY STATUS: NO RELEVANT PAST MEMORY AVAILABLE (baseline comparison without Hindsight).\n\n"
                f"[VERIFIED PRODUCT KNOWLEDGE BASE]\n{kb_text}\n\n"
                f"[CURRENT TURN INSTRUCTION]\n"
                f"Respond to the customer's message using ONLY the current conversation and verified knowledge base."
            )
            baseline_messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "system", "content": baseline_context},
                *history_for_prompt,
                {"role": "user", "content": clean_msg},
            ]
            baseline_res = self.llm_service.generate_completion(
                messages=baseline_messages
            )
            if baseline_res.success:
                baseline_text = baseline_res.content

        # 7. RETAIN new interaction in Hindsight
        retain_bundle = self.memory_service.retain_interaction(
            customer=customer,
            conversation_id=conversation_id,
            user_message=clean_msg,
            assistant_response=assistant_text,
            resolution_confirmed=resolution_confirmed,
            issue_summary=conv.get("issue_summary") or clean_msg[:180],
        )

        influence_explanation = self._build_influence_explanation(
            recall_bundle, categorized, reflect_bundle, clean_msg
        )

        # 8. Persist assistant response + transparent audit metadata in SQLite
        self.db.add_message(
            conversation_id=conversation_id,
            customer_id=customer_id,
            role="assistant",
            content=assistant_text,
            recalled_memories=[item.to_dict() for item in recall_bundle.items],
            recall_status=recall_bundle.status,
            retain_status=retain_bundle.status,
            metadata={
                "model": llm_result.model,
                "usage": llm_result.usage,
                "kb_titles": [a["title"] for a in matched_kb],
                "reflect_status": reflect_bundle.status if reflect_bundle else "skipped",
                "reflect_text": reflect_bundle.text if reflect_bundle else "",
                "baseline_without_memory": baseline_text or "",
                "influence_explanation": influence_explanation,
                "retain_error": retain_bundle.error_message or "",
                "recall_error": recall_bundle.error_message or "",
                "explicit_preference_detected": extract_explicit_preference(clean_msg) or "",
                "grounding_validation": grounding_info,
            },
        )

        ticket_status = "resolved" if resolution_confirmed else "open"
        self.db.upsert_ticket_for_conversation(
            customer_id=customer_id,
            conversation_id=conversation_id,
            subject=conv["title"] if prior_messages else clean_msg[:80],
            status=ticket_status,
            resolution_notes=(
                "Customer confirmed resolution in chat." if resolution_confirmed else ""
            ),
            confirmed_by_customer=resolution_confirmed,
        )
        if resolution_confirmed:
            self.db.update_conversation(conversation_id, status="resolved")

        return AgentTurnResult(
            success=True,
            user_message=clean_msg,
            assistant_response=assistant_text,
            error_message=None,
            recall_bundle=recall_bundle,
            reflect_bundle=reflect_bundle,
            retain_bundle=retain_bundle,
            categorized_memories=categorized,
            matched_kb_articles=matched_kb,
            baseline_without_memory=baseline_text,
            influence_explanation=influence_explanation,
            resolution_confirmed=resolution_confirmed,
            grounding_validation=grounding_info,
            usage=llm_result.usage,
        )

    @staticmethod
    def _build_influence_explanation(
        recall_bundle: RecallResultBundle,
        categorized: CategorizedMemories,
        reflect_bundle: Optional[ReflectResultBundle],
        user_message: str,
    ) -> str:
        if recall_bundle.status == "unconfigured":
            return (
                "Hindsight is not configured, so the agent generated this response using only "
                "the current conversation and the Verified Knowledge Base."
            )
        if recall_bundle.status == "failed":
            return (
                f"Hindsight recall failed ({recall_bundle.error_message}), so no prior memories "
                "were included in the prompt."
            )
        if recall_bundle.status == "not_found" or not recall_bundle.items:
            pref = extract_explicit_preference(user_message)
            if pref:
                return (
                    "No relevant past memory was found in Hindsight. The agent relied only on the "
                    "Verified Knowledge Base and the preference stated in this message."
                )
            return (
                "No relevant past memory was found in Hindsight. The agent relied solely on the "
                "current message and the Verified Knowledge Base without assuming prior history."
            )

        parts: List[str] = [
            f"Recalled {len(recall_bundle.items)} memory unit(s) from Hindsight."
        ]
        if categorized.previous_issues:
            parts.append(
                f"Identified {len(categorized.previous_issues)} prior issue record(s) to provide continuity."
            )
        if categorized.previous_resolutions:
            parts.append(
                f"Surfaced {len(categorized.previous_resolutions)} prior resolution record(s) to prioritize proven steps."
            )
        if categorized.customer_preferences:
            parts.append(
                f"Applied {len(categorized.customer_preferences)} recalled communication preference(s) to tailor response style."
            )
        if reflect_bundle and reflect_bundle.status == "success":
            parts.append("Used Hindsight Reflect synthesis to summarize cross-session context.")
        return " ".join(parts)
