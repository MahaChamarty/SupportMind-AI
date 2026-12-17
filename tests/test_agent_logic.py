"""Anti-hallucination, factual reliability, and agent workflow tests."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from src.agent_service import (
    SupportAgentService,
    is_resolution_confirmed_by_customer,
    match_kb_articles,
)
from src.config import AppConfig
from src.customer_service import CustomerService
from src.database import Database
from src.hindsight_service import (
    HindsightService,
    RecalledMemoryItem,
    RecallResultBundle,
    ReflectResultBundle,
    RetainResultBundle,
)
from src.llm_service import LLMCompletionResult, LLMService
from src.memory_service import MemoryService


def _setup_agent(tmp_path: Path):
    cfg = AppConfig(
        groq_api_key="gsk_test_dummy_1234567890",
        groq_model="openai/gpt-oss-120b",
        hindsight_api_key="hsk_test_dummy_1234567890",
        hindsight_base_url="https://api.hindsight.vectorize.io",
        sqlite_db_path=str(tmp_path / "agent_test.db"),
        request_timeout_seconds=10.0,
        app_env="test",
    )
    db = Database(cfg.sqlite_db_path)
    cust_svc = CustomerService(db)
    cust_svc.ensure_initialized()
    hs = HindsightService(cfg)
    ms = MemoryService(hs, db)
    llm = LLMService(cfg)
    agent = SupportAgentService(db=db, customer_service=cust_svc, memory_service=ms, llm_service=llm)
    return db, cust_svc, ms, llm, agent


def test_empty_message_rejected_and_resolution_cue_guard(tmp_path: Path) -> None:
    _, cust_svc, _, _, agent = _setup_agent(tmp_path)
    conv = cust_svc.start_new_conversation("cust_alex_morgan")
    res = agent.handle_user_message("cust_alex_morgan", conv["id"], "   ")
    assert res.success is False
    assert "enter a support message" in (res.error_message or "").lower()

    assert is_resolution_confirmed_by_customer("Thanks, that worked and sync is back!") is True
    assert is_resolution_confirmed_by_customer("It is still not resolved and not working.") is False


def test_agent_does_not_invent_history_when_memory_empty(tmp_path: Path) -> None:
    db, cust_svc, ms, llm, agent = _setup_agent(tmp_path)
    conv = cust_svc.start_new_conversation("cust_alex_morgan")

    ms.recall_for_customer = MagicMock(
        return_value=RecallResultBundle(
            status="not_found",
            items=[],
            bank_id="supportmind-cust-alex-morgan",
            query="email sync",
        )
    )
    ms.retain_interaction = MagicMock(
        return_value=RetainResultBundle(
            status="stored", items_count=1, bank_id="supportmind-cust-alex-morgan"
        )
    )
    captured_prompts = []

    def fake_llm(messages, temperature=0.2, max_tokens=1200):
        captured_prompts.append(messages)
        return LLMCompletionResult(
            success=True,
            content="I don't see prior history yet. Please check Settings > Integrations > Email Sync.",
            model="openai/gpt-oss-120b",
        )

    llm.generate_completion = MagicMock(side_effect=fake_llm)

    res = agent.handle_user_message(
        "cust_alex_morgan", conv["id"], "My email sync stopped working."
    )
    assert res.success is True
    assert res.recall_bundle.status == "not_found"
    assert res.baseline_without_memory is None  # No baseline needed when memory was empty
    prompt_blob = "\n".join(m["content"] for m in captured_prompts[0])
    assert "NO RELEVANT PAST MEMORY FOUND" in prompt_blob
    assert "Do NOT invent previous issues, resolutions, or preferences" in prompt_blob


def test_agent_handles_failed_recall_and_failed_retain_honestly(tmp_path: Path) -> None:
    db, cust_svc, ms, llm, agent = _setup_agent(tmp_path)
    conv = cust_svc.start_new_conversation("cust_priya_sharma")

    ms.recall_for_customer = MagicMock(
        return_value=RecallResultBundle(
            status="failed",
            items=[],
            bank_id="supportmind-cust-priya-sharma",
            query="duplicate contacts",
            error_message="Hindsight service is currently unreachable.",
        )
    )
    ms.retain_interaction = MagicMock(
        return_value=RetainResultBundle(
            status="failed",
            items_count=0,
            bank_id="supportmind-cust-priya-sharma",
            error_message="Hindsight retain timed out.",
        )
    )
    captured_prompts = []

    def fake_llm(messages, temperature=0.2, max_tokens=1200):
        captured_prompts.append(messages)
        return LLMCompletionResult(
            success=True,
            content="Let's walk through the CloudDesk deduplication workflow step by step.",
            model="openai/gpt-oss-120b",
        )

    llm.generate_completion = MagicMock(side_effect=fake_llm)

    res = agent.handle_user_message(
        "cust_priya_sharma", conv["id"], "We have duplicate customer records."
    )
    assert res.success is True
    assert res.recall_bundle.status == "failed"
    assert res.retain_bundle is not None and res.retain_bundle.status == "failed"

    prompt_blob = "\n".join(m["content"] for m in captured_prompts[0])
    assert "MEMORY STATUS: RETRIEVAL FAILED" in prompt_blob

    saved = db.get_messages(conv["id"])
    assistant_msg = [m for m in saved if m["role"] == "assistant"][0]
    assert assistant_msg["recall_status"] == "failed"
    assert assistant_msg["retain_status"] == "failed"
    assert "timed out" in assistant_msg["metadata"]["retain_error"].lower()


def test_agent_does_not_fabricate_on_llm_failure(tmp_path: Path) -> None:
    db, cust_svc, ms, llm, agent = _setup_agent(tmp_path)
    conv = cust_svc.start_new_conversation("cust_daniel_carter")

    ms.recall_for_customer = MagicMock(
        return_value=RecallResultBundle(
            status="not_found", items=[], bank_id="supportmind-cust-daniel-carter", query="slow"
        )
    )
    ms.retain_interaction = MagicMock()
    llm.generate_completion = MagicMock(
        return_value=LLMCompletionResult(
            success=False,
            content="",
            model="openai/gpt-oss-120b",
            error_message="Groq rate limit exceeded.",
        )
    )

    res = agent.handle_user_message(
        "cust_daniel_carter", conv["id"], "Dashboard loads slowly."
    )
    assert res.success is False
    assert "rate limit" in (res.error_message or "").lower()
    # Must NOT retain failed interaction as if it succeeded
    ms.retain_interaction.assert_not_called()


def test_agent_includes_policy_boundaries_and_baseline_comparison_when_recalled(tmp_path: Path) -> None:
    db, cust_svc, ms, llm, agent = _setup_agent(tmp_path)
    conv = cust_svc.start_new_conversation("cust_alex_morgan")

    recalled_item = RecalledMemoryItem(
        id="mem_1",
        text="Alex Morgan prefers short, direct steps. Previous issue: Email sync stopped. Confirmed resolution: Reconnect email and refresh OAuth permissions.",
        memory_type="experience",
        is_seeded_demo=False,
    )
    ms.recall_for_customer = MagicMock(
        return_value=RecallResultBundle(
            status="retrieved",
            items=[recalled_item],
            bank_id="supportmind-cust-alex-morgan",
            query="refund and email sync",
        )
    )
    ms.reflect_for_customer = MagicMock(
        return_value=ReflectResultBundle(
            status="success",
            text="Customer prefers short steps and previously resolved email sync via OAuth refresh.",
            based_on_count=1,
            bank_id="supportmind-cust-alex-morgan",
        )
    )
    ms.retain_interaction = MagicMock(
        return_value=RetainResultBundle(
            status="stored", items_count=1, bank_id="supportmind-cust-alex-morgan"
        )
    )

    llm.generate_completion = MagicMock(
        side_effect=[
            LLMCompletionResult(
                success=True,
                content="Short steps: 1) Reconnect email & refresh OAuth. For refunds, I must escalate to Billing.",
                model="openai/gpt-oss-120b",
            ),
            LLMCompletionResult(
                success=True,
                content="Generic baseline without remembered context.",
                model="openai/gpt-oss-120b",
            ),
        ]
    )

    # Query includes both refund policy question and email sync
    kb_matched = match_kb_articles(db.list_kb_articles(), "Can I get a refund for email sync downtime?")
    assert any(a["id"] == "kb_billing_policies_escalation" for a in kb_matched)

    res = agent.handle_user_message(
        "cust_alex_morgan", conv["id"], "Can I get a refund for email sync downtime?"
    )
    assert res.success is True
    assert res.baseline_without_memory == "Generic baseline without remembered context."
    assert res.reflect_bundle is not None and res.reflect_bundle.status == "success"
    assert "Recalled 1 memory unit(s)" in res.influence_explanation


def test_grounding_validator_catches_hallucinations_and_applies_safe_fallback(tmp_path: Path) -> None:
    from src.agent_service import validate_response_grounding

    db, cust_svc, ms, llm, agent = _setup_agent(tmp_path)
    conv = cust_svc.start_new_conversation("cust_alex_morgan")
    kb = match_kb_articles(db.list_kb_articles(), "email sync stopped")
    empty_recall = RecallResultBundle(
        status="not_found",
        items=[],
        bank_id="supportmind-cust-alex-morgan",
        query="email sync",
    )

    bad_draft = (
        "From our previous conversation, go to Settings > Integrations > Email Sync, "
        "ensure Mail.ReadWrite scope is enabled, share your password so I can test it, "
        "and I have escalated your ticket to Tier-2 support. Your issue is now resolved."
    )
    check = validate_response_grounding(
        response_text=bad_draft,
        matched_kb=kb,
        recall_bundle=empty_recall,
        user_message="My email sync stopped",
        resolution_confirmed=False,
    )
    assert check.is_valid is False
    kinds = {v.split(":")[0] for v in check.violations}
    assert "credential_solicitation" in kinds
    assert "unverified_ui_path" in kinds
    assert "unverified_oauth_scope" in kinds
    assert "unverified_escalation_or_policy" in kinds
    assert "premature_resolution_claim" in kinds
    assert "unverified_memory_claim" in kinds

    # Full agent flow: if both initial draft and retry fail validation, deterministic safe fallback triggers
    ms.recall_for_customer = MagicMock(return_value=empty_recall)
    ms.retain_interaction = MagicMock(
        return_value=RetainResultBundle(
            status="stored", items_count=1, bank_id="supportmind-cust-alex-morgan"
        )
    )
    llm.generate_completion = MagicMock(
        side_effect=[
            LLMCompletionResult(success=True, content=bad_draft, model="openai/gpt-oss-120b"),
            LLMCompletionResult(success=True, content=bad_draft, model="openai/gpt-oss-120b"),
        ]
    )
    res = agent.handle_user_message("cust_alex_morgan", conv["id"], "My email sync stopped")
    assert res.success is True
    assert res.grounding_validation["status"] == "fallback_applied"
    assert "Verified CloudDesk CRM Guidance" in res.assistant_response
    assert "share your password" not in res.assistant_response.lower()
    assert "Tier-2" not in res.assistant_response


def test_verified_kb_contains_no_invented_ui_paths_or_tier2_promises(tmp_path: Path) -> None:
    db, _, _, _, _ = _setup_agent(tmp_path)
    for art in db.list_kb_articles():
        joined = " ".join(art["verified_steps"])
        assert ">" not in joined, f"Invented menu path in {art['id']}"
        assert "Tier-2 Integrations" not in art["escalation_criteria"]

