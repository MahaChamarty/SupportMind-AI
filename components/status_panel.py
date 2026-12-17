"""About, System Status, Verified KB Browser, and Demo Controls page."""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st

from components.styles import esc
from src.config import AppConfig, redact_secret
from src.customer_service import CustomerService
from src.database import Database
from src.hindsight_service import HindsightStatus
from src.llm_service import GroqStatus
from src.memory_service import MemoryService


def render_status_panel(
    config: AppConfig,
    customer_service: CustomerService,
    memory_service: MemoryService,
    db: Database,
    hindsight_status: HindsightStatus,
    groq_status: GroqStatus,
    selected_customer: Dict[str, Any] | None,
) -> None:
    """Render system diagnostics, verified KB, and demo management controls."""
    st.markdown(
        """
        <div class="sm-card" style="border-left:4px solid #4F46E5;">
            <h2 style="margin:0; font-size:1.35rem; color:#0F172A;">About SupportMind AI &amp; System Status</h2>
            <p style="margin:0.25rem 0 0 0; font-size:0.88rem; color:#475569;">
                Live connection diagnostics, verified knowledge base boundaries, and safe demonstration controls.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    col_h, col_g = st.columns(2, gap="medium")
    with col_h:
        badge_h = (
            '<span class="sm-badge sm-badge-green">Verified Connected</span>'
            if hindsight_status.connected
            else '<span class="sm-badge sm-badge-red">Not Connected</span>'
        )
        st.markdown(
            f"""
            <div class="sm-card">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <h4 style="margin:0;">Hindsight Memory Engine</h4>
                    {badge_h}
                </div>
                <div style="font-size:0.84rem; color:#334155; margin-top:0.55rem;">
                    <div><strong>Endpoint:</strong> <code>{esc(config.hindsight_base_url)}</code></div>
                    <div><strong>API Key:</strong> <code>{esc(redact_secret(config.hindsight_api_key))}</code></div>
                    <div><strong>Status Detail:</strong> {esc(hindsight_status.message)}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with col_g:
        badge_g = (
            '<span class="sm-badge sm-badge-green">Verified Connected</span>'
            if (groq_status.connected and groq_status.model_available)
            else '<span class="sm-badge sm-badge-red">Not Ready</span>'
        )
        st.markdown(
            f"""
            <div class="sm-card">
                <div style="display:flex; justify-content:space-between; align-items:center;">
                    <h4 style="margin:0;">Groq Inference API</h4>
                    {badge_g}
                </div>
                <div style="font-size:0.84rem; color:#334155; margin-top:0.55rem;">
                    <div><strong>Configured Model:</strong> <code>{esc(config.groq_model)}</code></div>
                    <div><strong>API Key:</strong> <code>{esc(redact_secret(config.groq_api_key))}</code></div>
                    <div><strong>Status Detail:</strong> {esc(groq_status.message)}</div>
                </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    if groq_status.available_models:
        with st.expander("Available Models on Configured Groq Account", expanded=False):
            st.write(groq_status.available_models)

    st.markdown("---")
    st.subheader("Demo & Customer Management Controls")

    c1, c2, c3 = st.columns(3, gap="medium")
    with c1:
        st.markdown("**1. Load Synthetic Demo Profiles**")
        st.caption(
            "Loads the 3 CloudDesk CRM synthetic demo customers and Verified KB into SQLite. "
            "Does NOT fabricate Hindsight memories."
        )
        if st.button("Load Demo Customer Data", use_container_width=True):
            res = customer_service.reload_demo_data()
            st.success(
                f"Loaded {res['customers_loaded']} demo customer(s) and {res['kb_articles_loaded']} verified KB article(s)."
            )
            st.rerun()

    with c2:
        st.markdown("**2. Seed Demo Memory (Optional)**")
        st.caption(
            "Retains one explicitly labeled '[Seeded demonstration memory]' entry in Hindsight "
            "for the selected demo customer."
        )
        can_seed = bool(selected_customer and selected_customer.get("is_demo"))
        if st.button(
            "Seed Demonstration Memory",
            use_container_width=True,
            disabled=not can_seed,
        ):
            if selected_customer:
                with st.spinner("Retaining labeled demonstration memory in Hindsight..."):
                    seed_res = memory_service.seed_demo_memory_for_customer(selected_customer)
                if seed_res.status == "stored":
                    st.success(
                        f"Stored 'Seeded demonstration memory' in Hindsight bank {selected_customer['bank_id']}."
                    )
                else:
                    st.error(seed_res.error_message or "Failed to seed demonstration memory.")

    with c3:
        st.markdown("**3. Reset Local Demo Transcripts**")
        st.caption(
            "Clears local SQLite conversations for the selected customer to test a fresh returning session. "
            "Does NOT silently delete persistent Hindsight memory."
        )
        if st.button(
            "Reset Local Demo Conversations",
            use_container_width=True,
            disabled=not bool(selected_customer),
        ):
            if selected_customer:
                deleted = customer_service.reset_demo_conversations(selected_customer["id"])
                new_conv = customer_service.get_or_create_active_conversation(selected_customer["id"])
                st.session_state["active_conversation_id"] = new_conv["id"]
                st.session_state["_pending_conv_id"] = new_conv["id"]
                st.info(
                    f"Cleared {deleted} local conversation(s) for {selected_customer['name']}. "
                    "Persistent Hindsight memory remains intact."
                )
                st.rerun()

    st.markdown("---")
    with st.expander("Add Active (Non-Demo) Customer", expanded=False):
        with st.form("add_active_customer_form", clear_on_submit=True):
            fc1, fc2 = st.columns(2)
            with fc1:
                new_name = st.text_input("Customer Name *")
                new_email = st.text_input("Email")
            with fc2:
                new_company = st.text_input("Company")
                new_product = st.text_input("Product", value="CloudDesk CRM")
            add_sub = st.form_submit_button("Create Active Customer", type="primary")
        if add_sub:
            if not new_name.strip():
                st.warning("Customer name is required.")
            else:
                created = customer_service.create_custom_customer(
                    name=new_name,
                    email=new_email,
                    company=new_company,
                    product_name=new_product,
                )
                st.session_state["_pending_customer_id"] = created["id"]
                st.session_state["selected_customer_id"] = created["id"]
                conv = customer_service.get_or_create_active_conversation(created["id"])
                st.session_state["active_conversation_id"] = conv["id"]
                st.session_state["_pending_conv_id"] = conv["id"]
                st.success(
                    f"Created active customer '{created['name']}' with persistent bank '{created['bank_id']}'."
                )
                st.rerun()

    st.markdown("---")
    st.subheader("Verified CloudDesk CRM Knowledge Base")
    st.caption(
        "SupportMind AI strictly grounds troubleshooting and policy boundaries in these verified articles."
    )
    for art in db.list_kb_articles():
        with st.expander(f"[{art['category']}] {art['title']}"):
            st.markdown(f"**Symptoms:** {art['symptoms']}")
            st.markdown("**Verified Steps:**")
            for step in art["verified_steps"]:
                st.markdown(f"- {step}")
            st.markdown(f"**Escalation Criteria:** {art['escalation_criteria']}")
            st.markdown(f"**Policy Boundary:** {art['policy_notes']}")
