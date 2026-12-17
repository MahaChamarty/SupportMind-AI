"""Streamlit AppTest smoke tests across all navigation views."""

from __future__ import annotations

from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

PROJECT_DIR = Path(__file__).resolve().parent.parent


def test_streamlit_all_pages_render_without_exceptions(tmp_path: Path, monkeypatch) -> None:
    st.cache_resource.clear()
    monkeypatch.setenv("SQLITE_DB_PATH", str(tmp_path / "ui_smoke.db"))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("HINDSIGHT_API_KEY", raising=False)

    at = AppTest.from_file(str(PROJECT_DIR / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception

    # Navigate across all 4 sidebar radio pages
    for page in (
        "Customer Conversations",
        "Memory Insights",
        "About / System Status",
        "Support Dashboard",
    ):
        at.sidebar.radio[0].set_value(page).run()
        assert not at.exception, f"Exception rendering page: {page}"

    # Switch customer in sidebar and start a new conversation
    at.sidebar.selectbox[0].set_value("cust_priya_sharma").run()
    assert not at.exception
    new_conv_btns = [b for b in at.sidebar.button if "New Conversation" in b.label]
    assert len(new_conv_btns) == 1
    new_conv_btns[0].click().run()
    assert not at.exception

    # Verify Customer Conversations page no longer renders the right-side Memory Insights panel
    at.sidebar.radio[0].set_value("Customer Conversations").run()
    assert not at.exception
    chat_markdown = "\n".join(m.value for m in at.markdown)
    assert "How Recalled Context Affected This Response" not in chat_markdown
    assert "Recalled from persistent Hindsight memory" not in chat_markdown

    # Verify dedicated Memory Insights page does NOT show false "Recalled from persistent Hindsight memory" badge when empty/unconfigured
    at.sidebar.radio[0].set_value("Memory Insights").run()
    assert not at.exception
    insights_markdown = "\n".join(m.value for m in at.markdown)
    assert "Recalled from persistent Hindsight memory" not in insights_markdown
    assert "No relevant past memory found" in insights_markdown or "Hindsight Not Configured" in insights_markdown

    # Verify Support Dashboard does not contain HackWithHyderabad 4.0 badge
    at.sidebar.radio[0].set_value("Support Dashboard").run()
    assert not at.exception
    dash_markdown = "\n".join(m.value for m in at.markdown)
    assert "HackWithHyderabad 4.0" not in dash_markdown


def test_new_conversation_buttons_and_customer_switching(tmp_path: Path, monkeypatch) -> None:
    """Regression test: both New Conversation buttons create & select a new empty conversation."""
    from src.database import Database

    st.cache_resource.clear()
    db_path = tmp_path / "new_conv_regression.db"
    monkeypatch.setenv("SQLITE_DB_PATH", str(db_path))
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("HINDSIGHT_API_KEY", raising=False)

    at = AppTest.from_file(str(PROJECT_DIR / "app.py"), default_timeout=20)
    at.run()
    assert not at.exception

    # 1. Starting on Support Dashboard, click sidebar "New Conversation" -> must navigate to Customer Conversations
    assert at.sidebar.radio[0].value == "Support Dashboard"
    sidebar_new_btn = [b for b in at.sidebar.button if b.label == "New Conversation"][0]
    sidebar_new_btn.click().run()
    assert not at.exception
    assert at.sidebar.radio[0].value == "Customer Conversations"
    assert at.session_state["nav_page"] == "Customer Conversations"

    conv1_id = at.session_state["active_conversation_id"]
    assert conv1_id
    assert at.selectbox[0].value == conv1_id

    # Seed a message into conv1 so we can distinguish it from a newly created empty conversation
    db = Database(str(db_path))
    db.add_message(conv1_id, "cust_alex_morgan", "user", "Session 1 email sync problem")
    db.add_message(conv1_id, "cust_alex_morgan", "assistant", "Session 1 guidance")
    at.run()
    assert "Session 1 email sync problem" in "\n".join(m.value for m in at.markdown)

    # 2. Click chat-page "New Conversation" button -> must create & select conv2 (not revert to conv1!)
    chat_new_btn = [b for b in at.button if b.label == "New Conversation"][0]
    chat_new_btn.click().run()
    assert not at.exception

    conv2_id = at.session_state["active_conversation_id"]
    assert conv2_id != conv1_id
    assert at.selectbox[0].value == conv2_id
    assert any("(2 msgs)" in opt for opt in at.selectbox[0].options)
    assert any("Session 3" in opt and "(0 msgs)" in opt for opt in at.selectbox[0].options)
    chat_md = "\n".join(m.value for m in at.markdown)
    assert "Start a Support Conversation" in chat_md
    assert "Session 1 email sync problem" not in chat_md

    # 3. Click sidebar "New Conversation" button while on Customer Conversations -> creates & selects conv3
    sidebar_new_btn = [b for b in at.sidebar.button if b.label == "New Conversation"][0]
    sidebar_new_btn.click().run()
    assert not at.exception

    conv3_id = at.session_state["active_conversation_id"]
    assert conv3_id not in (conv1_id, conv2_id)
    assert at.selectbox[0].value == conv3_id
    assert len(at.selectbox[0].options) == 4  # initial empty + conv1 + conv2 + conv3

    # 4. Manually select conv1 from dropdown -> previous conversation history is preserved
    at.selectbox[0].set_value(conv1_id).run()
    assert not at.exception
    assert at.session_state["active_conversation_id"] == conv1_id
    assert "Session 1 email sync problem" in "\n".join(m.value for m in at.markdown)

    # 5. Switch customer to Priya Sharma -> selects Priya's conversation with zero Alex history
    at.sidebar.selectbox[0].set_value("cust_priya_sharma").run()
    assert not at.exception
    priya_conv_id = at.session_state["active_conversation_id"]
    assert priya_conv_id not in (conv1_id, conv2_id, conv3_id)
    priya_md = "\n".join(m.value for m in at.markdown)
    assert "Priya Sharma" in priya_md
    assert "Session 1 email sync problem" not in priya_md


