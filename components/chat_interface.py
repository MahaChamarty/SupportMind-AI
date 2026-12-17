"""Full-width Conversational Customer Support UI."""

from __future__ import annotations

import uuid
from typing import Any, Dict

import streamlit as st

from components.styles import esc
from src.agent_service import SupportAgentService
from src.customer_service import CustomerService
from src.hindsight_service import HindsightStatus
from src.llm_service import GroqStatus
from src.memory_service import MemoryService


def _on_conversation_select(cust_id: str) -> None:
    """Sync active_conversation_id when user manually picks a session in selectbox."""
    chosen_conv = st.session_state.get(f"conv_select_{cust_id}")
    if chosen_conv:
        st.session_state["active_conversation_id"] = chosen_conv
        st.session_state["last_turn_result"] = None


def render_chat_interface(
    customer: Dict[str, Any] | None,
    customer_service: CustomerService,
    agent_service: SupportAgentService,
    memory_service: MemoryService,
    hindsight_status: HindsightStatus,
    groq_status: GroqStatus,
) -> None:
    """Render the full-width conversational support interface."""
    if not customer:
        st.warning("No customer selected. Load demo customers or add a customer in System Status.")
        return

    customer_id = customer["id"]
    pending_conv_id = st.session_state.pop("_pending_conv_id", None)
    requested_conv_id = pending_conv_id or st.session_state.get("active_conversation_id")
    active_conv = customer_service.get_or_create_active_conversation(
        customer_id, requested_conv_id
    )
    st.session_state["active_conversation_id"] = active_conv["id"]
    conversations = customer_service.list_conversations(customer_id)

    # Customer Identity & Session Controls Header
    cust_badge = (
        '<span class="sm-badge sm-badge-indigo">Synthetic Demo Customer</span>'
        if customer["is_demo"]
        else '<span class="sm-badge sm-badge-green">Active Customer</span>'
    )
    status_badge = (
        '<span class="sm-badge sm-badge-green">Resolved</span>'
        if active_conv["status"] == "resolved"
        else '<span class="sm-badge sm-badge-slate">Open Session</span>'
    )

    st.markdown(
        f"""
        <div class="sm-card" style="padding:0.95rem 1.2rem; margin-bottom:0.75rem;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.5rem;">
                <div>
                    <span style="font-size:1.2rem; font-weight:700; color:#0F172A;">{esc(customer['name'])}</span>
                    <span style="color:#64748B; font-size:0.88rem;"> &middot; {esc(customer['company'] or 'Individual')} &middot; {esc(customer['email'] or 'No email')}</span>
                </div>
                <div>{cust_badge}{status_badge}</div>
            </div>
            <div style="font-size:0.81rem; color:#475569; margin-top:0.35rem;">
                Product: <strong>{esc(customer['product_name'])}</strong> &middot;
                Total Sessions: <strong>{len(conversations)}</strong>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Session Selector & Actions Bar
    col_sess, col_new, col_resolve = st.columns([2.8, 1, 1.2])
    with col_sess:
        conv_map = {c["id"]: c for c in conversations}
        conv_ids = list(conv_map.keys())
        select_key = f"conv_select_{customer_id}"
        # Always synchronize the selectbox state to active_conv before rendering
        st.session_state[select_key] = active_conv["id"]
        st.selectbox(
            "Conversation Session",
            options=conv_ids,
            format_func=lambda cid: f"{conv_map[cid]['title']} ({conv_map[cid]['message_count']} msgs)",
            key=select_key,
            on_change=_on_conversation_select,
            args=(customer_id,),
        )

    with col_new:
        st.markdown("<div style='height:1.72rem;'></div>", unsafe_allow_html=True)
        if st.button(
            "New Conversation",
            use_container_width=True,
            key=f"chat_new_conv_{customer_id}",
        ):
            new_conv = customer_service.start_new_conversation(customer_id)
            st.session_state["active_conversation_id"] = new_conv["id"]
            st.session_state["_pending_conv_id"] = new_conv["id"]
            st.session_state["last_turn_result"] = None
            st.rerun()

    with col_resolve:
        st.markdown("<div style='height:1.72rem;'></div>", unsafe_allow_html=True)
        if st.button(
            "Mark Issue Resolved",
            use_container_width=True,
            disabled=(active_conv["status"] == "resolved"),
            key=f"chat_mark_resolved_{active_conv['id']}",
            help="Use after the customer confirms the troubleshooting steps fixed the issue.",
        ):
            note = "Customer confirmed the issue was resolved during this support session."
            customer_service.confirm_resolution(customer_id, active_conv["id"], note)
            retain_res = memory_service.retain_interaction(
                customer=customer,
                conversation_id=active_conv["id"],
                user_message="Customer confirmed the troubleshooting steps resolved the issue.",
                assistant_response=note,
                resolution_confirmed=True,
                issue_summary=active_conv.get("issue_summary") or active_conv["title"],
            )
            if retain_res.status == "stored":
                st.success("Marked resolved and retained confirmed resolution in Hindsight.")
            elif retain_res.status == "pending":
                st.info("Marked resolved; Hindsight retention accepted for asynchronous processing.")
            else:
                st.warning(
                    f"Marked resolved in local ticket log, but Hindsight retention failed: {retain_res.error_message}"
                )
            st.rerun()

    # Non-blocking service alerts
    if not groq_status.connected or not groq_status.model_available:
        st.error(
            f"Groq LLM unavailable: {groq_status.message} Check GROQ_API_KEY and GROQ_MODEL in .env."
        )
    if not hindsight_status.connected:
        st.warning(
            f"Hindsight memory unavailable: {hindsight_status.message} "
            "Responses will run without persistent cross-session recall until Hindsight is connected."
        )

    messages = customer_service.get_messages(active_conv["id"])

    # Optional quick demo prompt buttons (convenient for live hackathon demo)
    scenario = customer.get("demo_scenario") or {}
    if customer["is_demo"] and scenario:
        with st.expander("Demo Scenario Quick Prompts (Optional)", expanded=False):
            st.caption(
                f"Synthetic scenario for {customer['name']}: {scenario.get('scenario_summary', '')}"
            )
            p1, p2 = st.columns(2)
            with p1:
                if st.button(
                    "Fill Session 1 Prompt",
                    use_container_width=True,
                    key=f"fill_p1_{customer_id}_{active_conv['id']}",
                ):
                    st.session_state[f"draft_msg_{active_conv['id']}"] = scenario.get(
                        "suggested_first_issue", ""
                    )
            with p2:
                if st.button(
                    "Fill Returning Session Prompt",
                    use_container_width=True,
                    key=f"fill_p2_{customer_id}_{active_conv['id']}",
                ):
                    st.session_state[f"draft_msg_{active_conv['id']}"] = scenario.get(
                        "suggested_followup_issue", ""
                    )

    # Full-width chat conversation area
    chat_container = st.container(height=500, border=True)
    with chat_container:
        if not messages:
            st.markdown(
                """
                <div style="text-align:center; padding:3rem 1.5rem; color:#64748B;">
                    <div style="font-weight:600; font-size:1.05rem; color:#1E293B;">Start a Support Conversation</div>
                    <div style="font-size:0.88rem; margin-top:0.4rem; max-width:640px; margin-left:auto; margin-right:auto;">
                        Describe the customer's issue below. SupportMind AI will query Hindsight for
                        prior customer context, generate an evidence-grounded response via Groq, and retain
                        the new experience for future sessions. Detailed memory diagnostics are available on
                        the Memory Insights page.
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            for msg in messages:
                avatar_role = "user" if msg["role"] == "user" else "assistant"
                with st.chat_message(avatar_role):
                    st.markdown(msg["content"])
                    if msg["role"] == "assistant":
                        r_stat = msg.get("recall_status", "not_applicable")
                        t_stat = msg.get("retain_status", "not_applicable")
                        recalled_n = len(msg.get("recalled_memories") or [])
                        meta = msg.get("metadata") or {}
                        caption_parts = []
                        if r_stat == "retrieved":
                            caption_parts.append(f"Hindsight Recall: {recalled_n} item(s)")
                        elif r_stat == "not_found":
                            caption_parts.append("Hindsight Recall: No relevant memories found")
                        elif r_stat == "failed":
                            caption_parts.append("Hindsight Recall: Failed")
                        elif r_stat == "unconfigured":
                            caption_parts.append("Hindsight Recall: Not configured")

                        if t_stat == "stored":
                            caption_parts.append("Retained in Hindsight")
                        elif t_stat == "pending":
                            caption_parts.append("Retention pending")
                        elif t_stat == "failed":
                            caption_parts.append("Retention failed")
                        elif t_stat == "unconfigured":
                            caption_parts.append("Retention unconfigured")

                        if meta.get("model"):
                            caption_parts.append(f"Model: {meta['model']}")
                        if caption_parts:
                            st.caption(" | ".join(caption_parts))

    # Full-width message submission form with duplicate-submission guard across reruns
    draft_key = f"draft_msg_{active_conv['id']}"
    if draft_key not in st.session_state:
        st.session_state[draft_key] = ""

    with st.form(key=f"chat_form_{active_conv['id']}", clear_on_submit=True):
        user_input = st.text_area(
            "Customer Support Message",
            value=st.session_state[draft_key],
            height=96,
            placeholder="Describe the CloudDesk CRM issue, error message, or follow-up...",
            label_visibility="collapsed",
        )
        col_opt, col_send = st.columns([3.0, 1.0])
        with col_opt:
            gen_baseline = st.checkbox(
                "Capture 'Without Memory' baseline when Hindsight recalls context",
                value=True,
                help="Generates an additional comparison response without Hindsight memory when memories are recalled.",
            )
        with col_send:
            submitted = st.form_submit_button(
                "Send Message",
                type="primary",
                use_container_width=True,
            )

    if submitted:
        st.session_state[draft_key] = ""
        clean_text = (user_input or "").strip()
        if not clean_text:
            st.warning("Please enter a support message before sending.")
        else:
            last_sig = st.session_state.get("last_submitted_sig")
            curr_sig = f"{active_conv['id']}::{clean_text}"
            if (
                messages
                and messages[-1]["role"] == "user"
                and messages[-1]["content"].strip() == clean_text
            ) or (last_sig == curr_sig and st.session_state.get("is_processing_turn")):
                st.info("Duplicate message submission prevented.")
            else:
                st.session_state["is_processing_turn"] = True
                st.session_state["last_submitted_sig"] = f"{curr_sig}::{uuid.uuid4().hex[:6]}"
                try:
                    with st.spinner(
                        "Recalling persistent Hindsight memory and generating grounded response..."
                    ):
                        turn = agent_service.handle_user_message(
                            customer_id=customer_id,
                            conversation_id=active_conv["id"],
                            user_message=clean_text,
                            generate_baseline_comparison=gen_baseline,
                        )
                    if not turn.success:
                        st.error(turn.error_message or "Support turn failed.")
                    st.session_state["last_turn_result"] = turn
                finally:
                    st.session_state["is_processing_turn"] = False
                st.rerun()
