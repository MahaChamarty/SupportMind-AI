"""Memory Insights panel and dedicated Hindsight memory inspection view."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

import streamlit as st

from components.learning_timeline import render_learning_progression_section
from components.styles import esc
from src.customer_service import CustomerService
from src.database import Database
from src.hindsight_service import RecalledMemoryItem
from src.memory_service import CategorizedMemories, MemoryService


def _render_memory_cards(
    title: str, items: List[RecalledMemoryItem], empty_hint: str
) -> None:
    st.markdown(
        f"<div style='font-size:0.86rem; font-weight:700; color:#1E293B; margin-top:0.65rem; margin-bottom:0.3rem;'>{esc(title)}</div>",
        unsafe_allow_html=True,
    )
    if not items:
        st.markdown(
            f"<div style='font-size:0.8rem; color:#64748B; margin-bottom:0.4rem;'>{esc(empty_hint)}</div>",
            unsafe_allow_html=True,
        )
        return
    for item in items:
        seeded_badge = (
            '<span class="sm-badge sm-badge-amber">Seeded demonstration memory</span>'
            if item.is_seeded_demo
            else '<span class="sm-badge sm-badge-indigo">Recalled from persistent Hindsight memory</span>'
        )
        ts = item.mentioned_at or item.occurred_start or "timestamp-unspecified"
        st.markdown(
            f"""
            <div class="sm-mem-item">
                <div style="margin-bottom:0.3rem;">{seeded_badge} <span class="sm-badge sm-badge-slate">{esc(item.memory_type)}</span></div>
                <div>{esc(item.text)}</div>
                <div class="sm-mem-meta">Recorded: {esc(ts)} {(" | Context: " + esc(item.context)) if item.context else ""}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )


def _get_latest_assistant_turn(
    customer_id: str, customer_service: CustomerService
) -> Optional[Dict[str, Any]]:
    conversations = customer_service.list_conversations(customer_id)
    for conv in conversations:
        msgs = customer_service.get_messages(conv["id"])
        for msg in reversed(msgs):
            if msg["role"] == "assistant":
                return msg
    return None


def _render_status_badges(latest_assistant: Optional[Dict[str, Any]]) -> None:
    """Render honest recall and retention status indicators for the latest turn."""
    if not latest_assistant:
        st.info("No support interactions recorded for this customer yet.")
        return

    recall_status = latest_assistant.get("recall_status", "not_applicable")
    retain_status = latest_assistant.get("retain_status", "not_applicable")
    meta = latest_assistant.get("metadata") or {}
    recalled_raw = latest_assistant.get("recalled_memories") or []

    c_rec, c_ret = st.columns(2)
    with c_rec:
        if recall_status == "retrieved":
            st.success(
                f"Recall Succeeded: Retrieved {len(recalled_raw)} relevant memory entry(ies) from Hindsight."
            )
        elif recall_status == "not_found":
            st.info("Recall Succeeded: No relevant past memory found.")
        elif recall_status == "unconfigured":
            st.warning("Recall Unavailable: Hindsight is not configured.")
        elif recall_status == "failed":
            st.error(
                f"Recall Failed: {meta.get('recall_error') or 'Hindsight recall encountered an error.'}"
            )
        else:
            st.info("Recall Status: Not executed for this message.")

    with c_ret:
        if retain_status == "stored":
            st.success("Retention Succeeded: Interaction persisted to Hindsight.")
        elif retain_status == "pending":
            st.info("Retention Pending: Hindsight accepted the interaction for background processing.")
        elif retain_status == "unconfigured":
            st.warning("Retention Unavailable: Hindsight is not configured.")
        elif retain_status == "failed":
            st.error(
                f"Retention Failed: {meta.get('retain_error') or 'Interaction could not be saved to Hindsight.'}"
            )
        elif retain_status == "skipped":
            st.warning("Retention Skipped: Turn did not complete cleanly.")
        else:
            st.info("Retention Status: Not applicable.")

    if meta.get("influence_explanation"):
        st.markdown(
            f"""
            <div class="sm-card-subtle">
                <div style="font-size:0.78rem; font-weight:700; text-transform:uppercase; color:#4338CA; margin-bottom:0.25rem;">
                    How Recalled Context Affected Latest Response
                </div>
                <div style="font-size:0.85rem; color:#1E293B;">{esc(meta['influence_explanation'])}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if meta.get("reflect_text"):
        st.markdown(
            f"""
            <div class="sm-card-subtle" style="border-left:3px solid #0EA5E9;">
                <div style="font-size:0.78rem; font-weight:700; text-transform:uppercase; color:#0369A1; margin-bottom:0.25rem;">
                    Hindsight Reflect Synthesis
                </div>
                <div style="font-size:0.85rem; color:#1E293B;">{esc(meta['reflect_text'])}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if recalled_raw:
        items = [
            RecalledMemoryItem(
                id=str(r.get("id", "")),
                text=str(r.get("text", "")),
                memory_type=str(r.get("memory_type", "experience")),
                context=str(r.get("context", "")),
                mentioned_at=r.get("mentioned_at"),
                occurred_start=r.get("occurred_start"),
                tags=list(r.get("tags") or []),
                metadata=dict(r.get("metadata") or {}),
                scores=dict(r.get("scores") or {}),
                is_seeded_demo=bool(r.get("is_seeded_demo", False)),
            )
            for r in recalled_raw
        ]
        _render_memory_cards("Memories Recalled on Latest Turn", items, "")


def render_memory_insights_page(
    customer: Optional[Dict[str, Any]],
    customer_service: CustomerService,
    memory_service: MemoryService,
    db: Database,
) -> None:
    """Render the dedicated Memory Insights & Learning Visualization page."""
    if not customer:
        st.markdown(
            """
            <div class="sm-card" style="border-left:4px solid #4F46E5;">
                <h2 style="margin:0; font-size:1.35rem; color:#0F172A;">Memory Insights &amp; Learning Progression</h2>
            </div>
            """,
            unsafe_allow_html=True,
        )
        st.warning("Select a customer in the sidebar to inspect persistent memory.")
        return

    latest_turn = _get_latest_assistant_turn(customer["id"], customer_service)
    bank_status, all_items, bank_err = memory_service.list_bank_memories(customer)

    # Honest top status badge reflecting actual latest recall / bank state
    latest_recall = (latest_turn or {}).get("recall_status", "not_applicable")
    if latest_recall == "failed" or bank_status == "failed":
        header_badge = '<span class="sm-badge sm-badge-red">Hindsight Recall Failed</span>'
    elif latest_recall == "unconfigured" or bank_status == "unconfigured":
        header_badge = '<span class="sm-badge sm-badge-amber">Hindsight Not Configured</span>'
    elif latest_recall == "retrieved" or (bank_status == "retrieved" and all_items):
        header_badge = '<span class="sm-badge sm-badge-indigo">Recalled from persistent Hindsight memory</span>'
    else:
        header_badge = '<span class="sm-badge sm-badge-slate">No relevant past memory found</span>'

    st.markdown(
        f"""
        <div class="sm-card" style="border-left:4px solid #4F46E5;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
                <div>
                    <h2 style="margin:0; font-size:1.35rem; color:#0F172A;">Memory Insights &amp; Learning Progression</h2>
                    <p style="margin:0.25rem 0 0 0; font-size:0.88rem; color:#475569;">
                        Inspect real memories recalled from and stored in Hindsight, operation statuses, and cross-session learning comparisons.
                    </p>
                </div>
                {header_badge}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab_bank, tab_learning, tab_audit = st.tabs(
        [
            "Hindsight Bank Explorer",
            "Learning Progression & Comparison",
            "Memory Audit Log",
        ]
    )

    with tab_bank:
        st.markdown(
            f"**Selected Customer:** {customer['name']} (`{customer['bank_id']}`) — "
            f"{'Synthetic Demo Profile' if customer['is_demo'] else 'Active Customer'}"
        )

        st.subheader("Latest Interaction Memory Status")
        _render_status_badges(latest_turn)

        st.markdown("---")
        col_q, col_btn = st.columns([4, 1])
        with col_q:
            probe_query = st.text_input(
                "Query Hindsight Memory (live recall)",
                placeholder="e.g., What issues, resolutions, or communication preferences are remembered?",
                key=f"insight_probe_query_{customer['id']}",
            )
        with col_btn:
            st.markdown("<div style='height:1.75rem;'></div>", unsafe_allow_html=True)
            run_probe = st.button("Run Recall", use_container_width=True, type="primary")

        if run_probe and probe_query.strip():
            with st.spinner("Querying Hindsight..."):
                probe_res = memory_service.recall_for_customer(
                    customer=customer,
                    query=probe_query.strip(),
                )
            if probe_res.status == "retrieved":
                st.success(f"Recalled {len(probe_res.items)} memory unit(s) from Hindsight.")
                _render_memory_cards("Live Recall Results", probe_res.items, "")
            elif probe_res.status == "not_found":
                st.info("No relevant past memory found.")
            else:
                st.error(probe_res.error_message or "Hindsight recall failed.")

        st.markdown("---")
        st.subheader("All Persisted Memories in Customer Bank")
        if bank_status == "retrieved":
            cat = CategorizedMemories.from_items(all_items)
            c1, c2 = st.columns(2)
            with c1:
                _render_memory_cards("Previous Issues", cat.previous_issues, "No issue memories yet.")
                _render_memory_cards("Customer Preferences", cat.customer_preferences, "No preference memories yet.")
                _render_memory_cards("Commitments & Follow-ups", cat.commitments_and_followups, "No follow-up memories yet.")
            with c2:
                _render_memory_cards("Solutions & Resolutions", cat.previous_resolutions, "No resolution memories yet.")
                _render_memory_cards("Environment & Product Context", cat.environment_context, "No environment memories yet.")
                if cat.other_memories:
                    _render_memory_cards("Other Stored Facts", cat.other_memories, "")
        elif bank_status == "not_found":
            st.info(
                "No relevant past memory found. Start a conversation with this customer to build real Hindsight memories."
            )
        else:
            st.error(bank_err or "Unable to fetch memories from Hindsight.")

    with tab_learning:
        render_learning_progression_section(customer, customer_service, db)

    with tab_audit:
        events = db.list_memory_events(customer_id=customer["id"], limit=50)
        if not events:
            st.info("No Hindsight memory operations recorded for this customer yet.")
        else:
            for ev in events:
                status_cls = (
                    "sm-badge-green"
                    if ev["status"] == "success"
                    else (
                        "sm-badge-amber"
                        if ev["status"] in ("empty", "pending")
                        else "sm-badge-red"
                    )
                )
                seed_tag = (
                    '<span class="sm-badge sm-badge-amber">Seeded demonstration memory</span>'
                    if ev["is_seeded_demo"]
                    else ""
                )
                st.markdown(
                    f"""
                    <div class="sm-card-subtle">
                        <span class="sm-badge sm-badge-indigo">{esc(ev['operation'].upper())}</span>
                        <span class="sm-badge {status_cls}">{esc(ev['status'].upper())}</span>
                        {seed_tag}
                        <span style="font-size:0.78rem; color:#64748B;">{esc(ev['created_at'])}</span>
                        <div style="font-size:0.86rem; color:#1E293B; margin-top:0.35rem;">{esc(ev['summary'])}</div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
