"""Unit tests for SQLite database, demo data loading, and customer service."""

from __future__ import annotations

from pathlib import Path

from src.customer_service import CustomerService
from src.database import Database
from src.demo_data import load_demo_data


def test_database_initialization_and_demo_data(tmp_path: Path) -> None:
    db_file = tmp_path / "test_supportmind.db"
    db = Database(str(db_file))
    svc = CustomerService(db)

    summary = load_demo_data(db)
    assert summary["customers_loaded"] == 3
    assert summary["kb_articles_loaded"] == 4

    customers = svc.list_customers()
    assert len(customers) == 3
    names = {c["name"] for c in customers}
    assert names == {"Alex Morgan", "Priya Sharma", "Daniel Carter"}
    assert all(c["is_demo"] is True for c in customers)
    # No fake memory events should be created when loading demo profiles
    assert db.list_memory_events() == []


def test_customer_switching_and_returning_metrics(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "test.db"))
    svc = CustomerService(db)
    svc.ensure_initialized()

    alex = svc.get_customer("cust_alex_morgan")
    priya = svc.get_customer("cust_priya_sharma")
    assert alex is not None and priya is not None
    assert alex["bank_id"] != priya["bank_id"]

    # Create two separate conversations for Alex -> counts as returning customer
    conv1 = svc.start_new_conversation(alex["id"])
    conv2 = svc.start_new_conversation(alex["id"])
    assert conv1["id"] != conv2["id"]

    db.add_message(conv1["id"], alex["id"], "user", "Email stopped syncing")
    db.add_message(conv2["id"], alex["id"], "user", "Email sync failed again")

    # Conversation isolation between Alex and Priya
    priya_convs = svc.list_conversations(priya["id"])
    assert len(priya_convs) == 0

    metrics = svc.get_dashboard_metrics()
    assert metrics["total_customers"] == 3
    assert metrics["returning_customers"] == 1
    assert metrics["total_user_interactions"] == 2


def test_confirm_resolution_and_local_reset(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "test_reset.db"))
    svc = CustomerService(db)
    svc.ensure_initialized()

    conv = svc.start_new_conversation("cust_daniel_carter")
    ticket = svc.confirm_resolution(
        "cust_daniel_carter", conv["id"], "Cleared cached widgets and reduced filters."
    )
    assert ticket["status"] == "resolved"
    assert ticket["confirmed_by_customer"] is True

    deleted = svc.reset_demo_conversations("cust_daniel_carter")
    assert deleted == 1
    assert svc.list_conversations("cust_daniel_carter") == []
    # Other customers remain untouched
    assert svc.get_customer("cust_alex_morgan") is not None
