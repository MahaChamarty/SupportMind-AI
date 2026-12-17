"""Sidebar navigation, customer selector, and live verified connection status."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

import streamlit as st

from components.styles import esc
from src.customer_service import CustomerService
from src.hindsight_service import HindsightStatus
from src.llm_service import GroqStatus

NAV_PAGES = [
    "Support Dashboard",
    "Customer Conversations",
    "Memory Insights",
    "About / System Status",
]


def _render_status_pill(label: str, status_state: str, detail: str) -> None:
    if status_state == "connected":
        dot_cls = "sm-dot-ok"
        short = "Connected"
    elif status_state in ("unconfigured", "model_unavailable"):
        dot_cls = "sm-dot-warn"
        short = "Setup Required" if status_state == "unconfigured" else "Model Issue"
    else:
        dot_cls = "sm-dot-err"
        short = "Auth Error" if status_state == "auth_error" else "Unavailable"

    st.markdown(
        f"""
        <div class="sm-status-pill" title="{esc(detail)}">
            <div><span class="sm-dot {dot_cls}"></span><strong>{esc(label)}:</strong> {esc(short)}</div>
            <div style="font-size:0.72rem; color:#94A3B8; margin-top:2px;">{esc(detail)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_sidebar(
    customer_service: CustomerService,
    hindsight_status: HindsightStatus,
    groq_status: GroqStatus,
    assets_dir: Path,
) -> tuple[str, Dict[str, Any] | None]:
    """Render sidebar and return (selected_page, selected_customer)."""
    with st.sidebar:
        logo_path = assets_dir / "logo.svg"
        col_logo, col_title = st.columns([1, 3.2])
        with col_logo:
            if logo_path.exists():
                st.image(str(logo_path), width=46)
        with col_title:
            st.markdown(
                """
                <div style="padding-top:2px;">
                    <div style="font-size:1.15rem; font-weight:700; color:#F8FAFC; letter-spacing:-0.01em;">SupportMind AI</div>
                    <div style="font-size:0.74rem; color:#94A3B8;">Memory-Powered Support</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

        st.markdown("---")
        st.markdown(
            "<div style='font-size:0.72rem; text-transform:uppercase; letter-spacing:0.06em; color:#94A3B8; margin-bottom:0.35rem;'>Navigation</div>",
            unsafe_allow_html=True,
        )

        pending_nav = st.session_state.pop("_pending_nav_page", None)
        if pending_nav in NAV_PAGES:
            st.session_state["nav_page"] = pending_nav
            st.session_state["sidebar_nav_radio"] = pending_nav

        current_page = st.session_state.get("nav_page", NAV_PAGES[0])
        if current_page not in NAV_PAGES:
            current_page = NAV_PAGES[0]
        if st.session_state.get("sidebar_nav_radio") not in NAV_PAGES:
            st.session_state["sidebar_nav_radio"] = current_page

        selected_page = st.radio(
            "Navigate",
            options=NAV_PAGES,
            label_visibility="collapsed",
            key="sidebar_nav_radio",
        )
        st.session_state["nav_page"] = selected_page

        st.markdown("---")
        st.markdown(
            "<div style='font-size:0.72rem; text-transform:uppercase; letter-spacing:0.06em; color:#94A3B8; margin-bottom:0.35rem;'>Customer Workspace</div>",
            unsafe_allow_html=True,
        )

        customers: List[Dict[str, Any]] = customer_service.list_customers()
        selected_customer: Dict[str, Any] | None = None

        if not customers:
            st.warning("No customer profiles loaded.")
        else:
            cust_map = {c["id"]: c for c in customers}
            cust_ids = list(cust_map.keys())
            pending_cust = st.session_state.pop("_pending_customer_id", None)
            if pending_cust in cust_map:
                st.session_state["selected_customer_id"] = pending_cust
                st.session_state["sidebar_customer_select"] = pending_cust

            current_cust_id = st.session_state.get("selected_customer_id", cust_ids[0])
            if current_cust_id not in cust_map:
                current_cust_id = cust_ids[0]
            if st.session_state.get("sidebar_customer_select") not in cust_map:
                st.session_state["sidebar_customer_select"] = current_cust_id

            def _format_customer_option(cid: str) -> str:
                c = cust_map[cid]
                tag = "Demo" if c["is_demo"] else "Active"
                return f"{c['name']} [{tag}]"

            chosen_id = st.selectbox(
                "Select Customer",
                options=cust_ids,
                format_func=_format_customer_option,
                key="sidebar_customer_select",
            )

            # Detect customer switch and update active conversation cleanly
            if chosen_id != st.session_state.get("selected_customer_id"):
                st.session_state["selected_customer_id"] = chosen_id
                active_conv = customer_service.get_or_create_active_conversation(chosen_id)
                st.session_state["active_conversation_id"] = active_conv["id"]
                st.session_state["last_turn_result"] = None

            selected_customer = cust_map[chosen_id]
            customer_type_badge = (
                "Synthetic Demo Customer"
                if selected_customer["is_demo"]
                else "Active Customer"
            )
            badge_bg = "#312E81" if selected_customer["is_demo"] else "#065F46"
            st.markdown(
                f"""
                <div style="font-size:0.76rem; color:#CBD5E1; margin-top:-0.25rem; margin-bottom:0.65rem;">
                    <span style="display:inline-block; background:{badge_bg}; color:#F8FAFC; padding:2px 8px; border-radius:999px; font-size:0.7rem; font-weight:600;">
                        {esc(customer_type_badge)}
                    </span>
                    <div style="margin-top:4px; color:#94A3B8;">Product: {esc(selected_customer['product_name'])}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )

            if st.button(
                "New Conversation",
                use_container_width=True,
                key="sidebar_new_conv_btn",
            ):
                new_conv = customer_service.start_new_conversation(selected_customer["id"])
                st.session_state["active_conversation_id"] = new_conv["id"]
                st.session_state["_pending_conv_id"] = new_conv["id"]
                st.session_state["last_turn_result"] = None
                st.session_state["_pending_nav_page"] = "Customer Conversations"
                st.rerun()

        st.markdown("---")
        st.markdown(
            "<div style='font-size:0.72rem; text-transform:uppercase; letter-spacing:0.06em; color:#94A3B8; margin-bottom:0.45rem;'>Verified Service Status</div>",
            unsafe_allow_html=True,
        )

        _render_status_pill(
            "Hindsight Memory",
            hindsight_status.state,
            hindsight_status.message,
        )
        _render_status_pill(
            "Groq LLM",
            groq_status.state,
            groq_status.message,
        )

        if st.button(
            "Re-verify Connections",
            use_container_width=True,
            key="sidebar_reverify_btn",
        ):
            st.session_state["force_reverify"] = True
            st.rerun()

    return selected_page, selected_customer
