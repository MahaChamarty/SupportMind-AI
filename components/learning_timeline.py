"""Memory Learning Visualization & cross-session comparison component."""

from __future__ import annotations

from typing import Any, Dict, List

import streamlit as st

from components.styles import esc
from src.customer_service import CustomerService
from src.database import Database


def render_learning_progression_section(
    customer: Dict[str, Any],
    customer_service: CustomerService,
    db: Database,
) -> None:
    """Render the learning progression stages, timeline, and real comparison."""
    conversations = customer_service.list_conversations(customer["id"])
    events = db.list_memory_events(customer_id=customer["id"], limit=100)

    # Collect all messages chronologically across conversations for this customer
    all_turns: List[Dict[str, Any]] = []
    for conv in reversed(conversations):
        msgs = customer_service.get_messages(conv["id"])
        for m in msgs:
            if m["role"] == "assistant":
                all_turns.append({"conversation": conv, "message": m})

    has_first = len(all_turns) >= 1
    has_recalled_issue = any(
        t["message"].get("recall_status") == "retrieved" for t in all_turns
    )
    has_returning = len(conversations) >= 2 and has_recalled_issue
    has_resolution_recall = any(
        t["message"].get("recall_status") == "retrieved"
        and any(
            k in str(mem.get("text", "")).lower()
            for mem in (t["message"].get("recalled_memories") or [])
            for k in ("resolved", "resolution", "confirmed", "reconnected", "merged", "cleared")
        )
        for t in all_turns
    )

    st.subheader("Learning Progression Stages")
    st.caption(
        "Each stage reflects verified interactions and actual Hindsight recall/retention events for this customer."
    )

    stages = [
        (
            "1. First Interaction",
            "Agent starts with little or no customer context and relies on the Verified Knowledge Base.",
            has_first,
        ),
        (
            "2. Later Interaction",
            "Agent recalls previous issue context from persistent Hindsight memory.",
            has_recalled_issue,
        ),
        (
            "3. Returning Customer",
            "Across a separate session, agent adapts tone and format using learned preferences.",
            has_returning,
        ),
        (
            "4. Repeated Issue",
            "Agent surfaces previously confirmed resolution steps instead of starting from scratch.",
            has_resolution_recall,
        ),
    ]

    cols = st.columns(4)
    for col, (title, desc, achieved) in zip(cols, stages):
        badge = (
            '<span class="sm-badge sm-badge-green">Observed</span>'
            if achieved
            else '<span class="sm-badge sm-badge-slate">Pending</span>'
        )
        border = "#10B981" if achieved else "#CBD5E1"
        with col:
            st.markdown(
                f"""
                <div class="sm-card" style="border-top:3px solid {border}; min-height:145px;">
                    <div style="margin-bottom:0.4rem;">{badge}</div>
                    <div style="font-weight:700; font-size:0.9rem; color:#0F172A;">{esc(title)}</div>
                    <div style="font-size:0.8rem; color:#475569; margin-top:0.35rem;">{esc(desc)}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

    st.markdown("---")
    st.subheader("Comparison: Without Remembered Context vs. With Hindsight-Recalled Context")

    # Find latest turn that actually has both recalled memories and a generated baseline
    comparable_turns = [
        t
        for t in reversed(all_turns)
        if t["message"].get("recall_status") == "retrieved"
        and (t["message"].get("metadata") or {}).get("baseline_without_memory")
    ]

    if not comparable_turns:
        st.info(
            "No memory-assisted comparison turn has been captured for this customer yet. "
            "Complete an initial interaction so Hindsight retains context, then start a new "
            "conversation and ask a follow-up question to view the live side-by-side comparison."
        )
    else:
        options = {
            t["message"]["id"]: f"{t['conversation']['title']} — {t['message']['created_at'][:19]}"
            for t in comparable_turns
        }
        selected_msg_id = st.selectbox(
            "Select Memory-Assisted Turn to Compare",
            options=list(options.keys()),
            format_func=lambda mid: options[mid],
            key=f"compare_turn_select_{customer['id']}",
        )
        chosen = next(t for t in comparable_turns if t["message"]["id"] == selected_msg_id)
        msg = chosen["message"]
        meta = msg.get("metadata") or {}
        recalled = msg.get("recalled_memories") or []

        st.markdown(
            f"**Recalled Hindsight Context Used ({len(recalled)} memory unit(s)):**"
        )
        for mem in recalled:
            label = (
                "Seeded demonstration memory"
                if mem.get("is_seeded_demo")
                else "Recalled from persistent Hindsight memory"
            )
            st.markdown(
                f"""
                <div class="sm-mem-item">
                    <span class="sm-badge sm-badge-indigo">{esc(label)}</span>
                    <span class="sm-badge sm-badge-slate">{esc(mem.get('memory_type', 'experience'))}</span>
                    <div style="margin-top:0.25rem;">{esc(mem.get('text', ''))}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        c_left, c_right = st.columns(2, gap="medium")
        with c_left:
            st.markdown(
                """
                <div class="sm-compare-box sm-compare-box-baseline">
                    <span class="sm-badge sm-badge-slate">Baseline</span>
                    <h4 style="margin:0.4rem 0 0.5rem 0; color:#334155;">Without Remembered Context</h4>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown(meta.get("baseline_without_memory", ""))

        with c_right:
            st.markdown(
                """
                <div class="sm-compare-box sm-compare-box-hindsight">
                    <span class="sm-badge sm-badge-indigo">Hindsight Enabled</span>
                    <h4 style="margin:0.4rem 0 0.5rem 0; color:#312E81;">With Hindsight-Recalled Context</h4>
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.markdown(msg.get("content", ""))

        if meta.get("influence_explanation"):
            st.caption(f"Context Impact: {meta['influence_explanation']}")

    st.markdown("---")
    st.subheader("Interaction & Understanding Timeline")

    if not all_turns and not events:
        st.info("No interaction timeline yet for this customer.")
        return

    for idx, turn in enumerate(all_turns, start=1):
        conv = turn["conversation"]
        msg = turn["message"]
        recall_st = msg.get("recall_status", "not_applicable")
        retain_st = msg.get("retain_status", "not_applicable")
        recalled_count = len(msg.get("recalled_memories") or [])
        meta = msg.get("metadata") or {}

        recall_badge = (
            f'<span class="sm-badge sm-badge-indigo">Recalled {recalled_count} memory item(s)</span>'
            if recall_st == "retrieved"
            else (
                '<span class="sm-badge sm-badge-slate">No prior memory found</span>'
                if recall_st == "not_found"
                else f'<span class="sm-badge sm-badge-red">Recall {esc(recall_st)}</span>'
            )
        )
        retain_badge = (
            '<span class="sm-badge sm-badge-green">Retained in Hindsight</span>'
            if retain_st == "stored"
            else f'<span class="sm-badge sm-badge-amber">Retain: {esc(retain_st)}</span>'
        )
        st.markdown(
            f"""
            <div class="sm-card-subtle" style="border-left:4px solid #4F46E5;">
                <div style="display:flex; justify-content:space-between; flex-wrap:wrap; gap:0.4rem;">
                    <div><strong>Turn {idx}</strong> &middot; {esc(conv['title'])}</div>
                    <div>{recall_badge}{retain_badge}</div>
                </div>
                <div style="font-size:0.83rem; color:#334155; margin-top:0.35rem;">
                    {esc(meta.get('influence_explanation') or 'Support turn completed.')}
                </div>
                <div style="font-size:0.74rem; color:#64748B; margin-top:0.25rem;">{esc(msg['created_at'])}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
