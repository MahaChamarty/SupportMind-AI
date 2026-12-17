"""SupportMind AI — Memory-Powered Customer Support Agent (Streamlit Entrypoint)."""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from components.chat_interface import render_chat_interface
from components.dashboard import render_dashboard
from components.memory_insights import render_memory_insights_page
from components.sidebar import render_sidebar
from components.status_panel import render_status_panel
from components.styles import inject_global_styles
from src.agent_service import SupportAgentService
from src.config import PROJECT_ROOT, configure_logging, load_config
from src.customer_service import CustomerService
from src.database import Database, DatabaseError
from src.hindsight_service import HindsightService
from src.llm_service import LLMService
from src.memory_service import MemoryService

configure_logging()

st.set_page_config(
    page_title="SupportMind AI — Memory-Powered Customer Support",
    page_icon=str(PROJECT_ROOT / "assets" / "logo.svg"),
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource(show_spinner=False)
def init_services(_db_path_key: str = ""):
    """Initialize config, database, and core backend services once per server process."""
    config = load_config()
    db = Database(config.sqlite_db_path)
    customer_service = CustomerService(db)
    customer_service.ensure_initialized()

    hindsight_service = HindsightService(config)
    llm_service = LLMService(config)
    memory_service = MemoryService(hindsight_service, db)
    agent_service = SupportAgentService(
        db=db,
        customer_service=customer_service,
        memory_service=memory_service,
        llm_service=llm_service,
    )
    return config, db, customer_service, hindsight_service, llm_service, memory_service, agent_service


def main() -> None:
    inject_global_styles()

    try:
        (
            config,
            db,
            customer_service,
            hindsight_service,
            llm_service,
            memory_service,
            agent_service,
        ) = init_services(os.getenv("SQLITE_DB_PATH", ""))
    except DatabaseError as exc:
        st.error(f"Database initialization error: {exc}")
        st.stop()
    except Exception as exc:
        st.error(f"Application startup error: {exc}")
        st.stop()

    # Verify external service connections honestly (cached in session_state until user clicks Re-verify)
    force_reverify = st.session_state.pop("force_reverify", False)
    if force_reverify or "hindsight_status" not in st.session_state:
        # Reload config in case .env was updated while app was running
        if force_reverify:
            st.cache_resource.clear()
            (
                config,
                db,
                customer_service,
                hindsight_service,
                llm_service,
                memory_service,
                agent_service,
            ) = init_services(os.getenv("SQLITE_DB_PATH", ""))
        customers = customer_service.list_customers()
        probe_bank = customers[0]["bank_id"] if customers else None
        st.session_state["hindsight_status"] = hindsight_service.verify_connection(
            probe_bank_id=probe_bank
        )
        st.session_state["groq_status"] = llm_service.verify_connection()

    hindsight_status = st.session_state["hindsight_status"]
    groq_status = st.session_state["groq_status"]

    selected_page, selected_customer = render_sidebar(
        customer_service=customer_service,
        hindsight_status=hindsight_status,
        groq_status=groq_status,
        assets_dir=Path(PROJECT_ROOT) / "assets",
    )

    if selected_page == "Support Dashboard":
        render_dashboard(
            customer_service=customer_service,
            hindsight_status=hindsight_status,
            groq_status=groq_status,
        )
    elif selected_page == "Customer Conversations":
        render_chat_interface(
            customer=selected_customer,
            customer_service=customer_service,
            agent_service=agent_service,
            memory_service=memory_service,
            hindsight_status=hindsight_status,
            groq_status=groq_status,
        )
    elif selected_page == "Memory Insights":
        render_memory_insights_page(
            customer=selected_customer,
            customer_service=customer_service,
            memory_service=memory_service,
            db=db,
        )
    else:
        render_status_panel(
            config=config,
            customer_service=customer_service,
            memory_service=memory_service,
            db=db,
            hindsight_status=hindsight_status,
            groq_status=groq_status,
            selected_customer=selected_customer,
        )


if __name__ == "__main__":
    main()
