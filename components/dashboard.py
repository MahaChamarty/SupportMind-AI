"""Main Support Dashboard view."""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

from components.styles import esc
from src.customer_service import CustomerService
from src.hindsight_service import HindsightStatus
from src.llm_service import GroqStatus


def render_dashboard(
    customer_service: CustomerService,
    hindsight_status: HindsightStatus,
    groq_status: GroqStatus,
) -> None:
    """Render the SupportMind AI overview dashboard."""
    metrics = customer_service.get_dashboard_metrics()
    customers = customer_service.list_customers()

    st.markdown(
        """
        <div class="sm-hero">
            <div style="display:flex; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; gap:0.75rem;">
                <div>
                    <h1 style="font-size:1.75rem; font-weight:700; margin-top:0;">
                        SupportMind AI — Memory-Powered Customer Support
                    </h1>
                    <p style="color:#CBD5E1; font-size:0.96rem; margin-top:0.45rem; max-width:820px;">
                        An evidence-grounded customer support agent powered by persistent Hindsight memory
                        and Groq inference. Across separate sessions, the agent recalls prior issues,
                        learns communication preferences, and surfaces proven resolutions without fabricating context.
                    </p>
                </div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Persistent Hindsight Memory Banner (strictly honest)
    if hindsight_status.connected:
        st.markdown(
            f"""
            <div class="sm-card" style="border-left:4px solid #10B981; background:#F0FDF4; border-color:#BBF7D0;">
                <span class="sm-badge sm-badge-green">Persistent Memory Active</span>
                <strong>Hindsight Cloud / Engine Connected</strong> — {esc(hindsight_status.message)}.
                Each customer has a dedicated persistent memory bank that survives sessions and app restarts.
            </div>
            """,
            unsafe_allow_html=True,
        )
    else:
        st.markdown(
            f"""
            <div class="sm-card" style="border-left:4px solid #F59E0B; background:#FFFBEB; border-color:#FDE68A;">
                <span class="sm-badge sm-badge-amber">Hindsight Setup Required</span>
                <strong>Persistent Memory Offline</strong> — {esc(hindsight_status.message)}.
                Configure <code>HINDSIGHT_API_KEY</code> and <code>HINDSIGHT_BASE_URL</code> in <code>.env</code> to enable persistent recall and retention.
            </div>
            """,
            unsafe_allow_html=True,
        )

    if not groq_status.connected or not groq_status.model_available:
        st.warning(
            f"Groq LLM status: {groq_status.message} Configure GROQ_API_KEY in .env and re-verify in the sidebar."
        )

    # 4 Key Metric Cards (strictly factual counts)
    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.markdown(
            f"""
            <div class="sm-metric">
                <div class="sm-metric-label">Total Customers</div>
                <div class="sm-metric-value">{metrics['total_customers']}</div>
                <div class="sm-metric-sub">{metrics['demo_customers']} synthetic demo profile(s)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            f"""
            <div class="sm-metric">
                <div class="sm-metric-label">Support Interactions</div>
                <div class="sm-metric-value">{metrics['total_user_interactions']}</div>
                <div class="sm-metric-sub">Across {metrics['total_conversations']} conversation(s)</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c3:
        mem_label = "Connected" if hindsight_status.connected else "Unavailable"
        st.markdown(
            f"""
            <div class="sm-metric">
                <div class="sm-metric-label">Hindsight Memory Ops</div>
                <div class="sm-metric-value">{metrics['successful_retains']} retained</div>
                <div class="sm-metric-sub">{metrics['successful_recalls']} recall(s) | Status: {esc(mem_label)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
    with c4:
        st.markdown(
            f"""
            <div class="sm-metric">
                <div class="sm-metric-label">Returning Customers</div>
                <div class="sm-metric-value">{metrics['returning_customers']}</div>
                <div class="sm-metric-sub">Customers with 2+ support sessions</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:0.65rem;'></div>", unsafe_allow_html=True)

    col_flow, col_customers = st.columns([1.05, 1.35], gap="large")

    with col_flow:
        st.markdown(
            """
            <div class="sm-card">
                <h3 style="margin-top:0; font-size:1.05rem; color:#0F172A;">Persistent Memory Learning Loop</h3>
                <p style="font-size:0.85rem; color:#475569; margin-bottom:0.75rem;">
                    How SupportMind AI combines Hindsight retain, recall, and reflect across separate customer sessions:
                </p>
                <div class="sm-flow-wrap">
                    <div class="sm-flow-step">1. Customer Interaction</div>
                    <div class="sm-flow-arrow">&darr;</div>
                    <div class="sm-flow-step">2. AI Understands Issue</div>
                    <div class="sm-flow-arrow">&darr;</div>
                    <div class="sm-flow-step sm-flow-step-highlight">3. Hindsight Recalls Past Context</div>
                    <div class="sm-flow-arrow">&darr;</div>
                    <div class="sm-flow-step">4. AI Generates Personalized Support</div>
                    <div class="sm-flow-arrow">&darr;</div>
                    <div class="sm-flow-step sm-flow-step-highlight">5. Hindsight Retains New Experience</div>
                    <div class="sm-flow-arrow">&darr;</div>
                    <div class="sm-flow-step">6. Future Interactions Improve</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_customers:
        st.markdown(
            """
            <div class="sm-card" style="margin-bottom:0.65rem;">
                <h3 style="margin-top:0; margin-bottom:0.25rem; font-size:1.05rem; color:#0F172A;">Customer Directory &amp; Demo Profiles</h3>
                <p style="font-size:0.85rem; color:#475569; margin-bottom:0;">
                    Select any customer below to start or resume a support conversation. Synthetic demo profiles
                    begin with clean Hindsight banks unless you chat with them or explicitly seed demo memory.
                </p>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if not customers:
            if st.button("Load Demo Customers", type="primary"):
                customer_service.reload_demo_data()
                st.rerun()
        else:
            for cust in customers:
                convs = customer_service.list_conversations(cust["id"])
                scenario = cust.get("demo_scenario") or {}
                badge_html = (
                    '<span class="sm-badge sm-badge-indigo">Synthetic Demo</span>'
                    if cust["is_demo"]
                    else '<span class="sm-badge sm-badge-green">Active Customer</span>'
                )
                with st.container():
                    st.markdown(
                        f"""
                        <div class="sm-card-subtle">
                            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:0.4rem;">
                                <div>
                                    <strong style="font-size:0.96rem; color:#0F172A;">{esc(cust['name'])}</strong>
                                    <span style="color:#64748B; font-size:0.83rem;"> &middot; {esc(cust['company'] or 'Individual')}</span>
                                </div>
                                <div>
                                    {badge_html}
                                    <span class="sm-badge sm-badge-slate">{len(convs)} session(s)</span>
                                </div>
                            </div>
                            <div style="font-size:0.82rem; color:#475569; margin-top:0.35rem;">
                                Product: <strong>{esc(cust['product_name'])}</strong> &middot;
                                Bank ID: <code>{esc(cust['bank_id'])}</code>
                            </div>
                            {"<div style='font-size:0.8rem; color:#64748B; margin-top:0.25rem;'>Demo scenario: " + esc(scenario.get('scenario_summary', '')) + "</div>" if scenario.get('scenario_summary') else ""}
                        </div>
                        """,
                        unsafe_allow_html=True,
                    )
                    if st.button(
                        f"Open Support Chat for {cust['name']}",
                        key=f"dash_open_{cust['id']}",
                        use_container_width=True,
                    ):
                        st.session_state["_pending_customer_id"] = cust["id"]
                        st.session_state["selected_customer_id"] = cust["id"]
                        active = customer_service.get_or_create_active_conversation(cust["id"])
                        st.session_state["active_conversation_id"] = active["id"]
                        st.session_state["_pending_conv_id"] = active["id"]
                        st.session_state["_pending_nav_page"] = "Customer Conversations"
                        st.rerun()
