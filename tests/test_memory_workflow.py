"""Unit tests for Hindsight memory workflow, customer isolation, and error honesty."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

from src.config import AppConfig
from src.customer_service import CustomerService
from src.database import Database
from src.hindsight_service import HindsightService
from src.memory_service import MemoryService, extract_explicit_preference, sanitize_for_memory


def _make_config(tmp_path: Path, with_key: bool = True) -> AppConfig:
    return AppConfig(
        groq_api_key="gsk_test_dummy_key_1234567890",
        groq_model="openai/gpt-oss-120b",
        hindsight_api_key="hsk_test_dummy_key_1234567890" if with_key else "",
        hindsight_base_url="https://api.hindsight.vectorize.io",
        sqlite_db_path=str(tmp_path / "mem_test.db"),
        request_timeout_seconds=10.0,
        app_env="test",
    )


def test_secret_sanitization_and_preference_extraction() -> None:
    raw = "My token is gsk_AbCdEfGhIjKlMnOpQrStUvWxYz and I prefer short, direct steps."
    cleaned = sanitize_for_memory(raw)
    assert "gsk_AbCdEfGhIjKlMnOpQrStUvWxYz" not in cleaned
    assert "[REDACTED_CREDENTIAL]" in cleaned

    pref = extract_explicit_preference("Please keep troubleshooting steps short and direct.")
    assert pref is not None and "short and direct" in pref.lower()
    assert extract_explicit_preference("My dashboard is slow today.") is None


def test_unconfigured_hindsight_reports_honestly(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, with_key=False)
    db = Database(cfg.sqlite_db_path)
    cust_svc = CustomerService(db)
    cust_svc.ensure_initialized()
    alex = cust_svc.get_customer("cust_alex_morgan")
    assert alex is not None

    hs = HindsightService(cfg)
    ms = MemoryService(hs, db)

    recall = ms.recall_for_customer(alex, "email sync issue")
    assert recall.status == "unconfigured"
    assert recall.items == []

    retain = ms.retain_customer_memory if hasattr(ms, "retain_customer_memory") else ms.retain_interaction(
        customer=alex,
        conversation_id="conv_1",
        user_message="Help",
        assistant_response="Steps",
    )
    assert retain.status == "unconfigured"


def test_customer_isolation_and_cross_session_persistence(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, with_key=True)
    db = Database(cfg.sqlite_db_path)
    cust_svc = CustomerService(db)
    cust_svc.ensure_initialized()
    alex = cust_svc.get_customer("cust_alex_morgan")
    assert alex is not None

    # In-memory mock of Hindsight client storing per-bank memories
    bank_store: dict[str, list[dict]] = {}
    mock_client = MagicMock()
    mock_client.create_bank.return_value = SimpleNamespace(bank_id=alex["bank_id"])

    def fake_retain(bank_id, content, timestamp=None, context=None, document_id=None, metadata=None, tags=None, retain_async=False):
        bank_store.setdefault(bank_id, []).append(
            {
                "id": f"mem_{len(bank_store.get(bank_id, [])) + 1}",
                "text": content,
                "type": "experience",
                "context": context or "",
                "metadata": metadata or {},
                "tags": tags or [],
                "mentioned_at": timestamp,
            }
        )
        return SimpleNamespace(success=True, bank_id=bank_id, items_count=1)

    def fake_recall(bank_id, query, types=None, max_tokens=4096, budget="mid"):
        # Include an injected mismatched-customer record to verify isolation guard!
        items = [SimpleNamespace(**m) for m in bank_store.get(bank_id, [])]
        items.append(
            SimpleNamespace(
                id="mem_leaked",
                text="Priya merged duplicate records",
                type="experience",
                context="other customer",
                metadata={"customer_id": "cust_priya_sharma"},
                tags=[],
                mentioned_at="2026-01-01T00:00:00Z",
            )
        )
        return SimpleNamespace(results=items)

    mock_client.retain.side_effect = fake_retain
    mock_client.recall.side_effect = fake_recall

    hs = HindsightService(cfg)
    hs._client = mock_client
    ms = MemoryService(hs, db)

    # Session 1 retains Alex's interaction
    ret = ms.retain_interaction(
        customer=alex,
        conversation_id="conv_session_1",
        user_message="Email sync stopped. Keep steps short and direct.",
        assistant_response="Reconnect email and refresh OAuth permissions.",
        resolution_confirmed=True,
    )
    assert ret.status == "stored"

    # Session 2 recalls for Alex and strictly filters out Priya's leaked memory
    rec = ms.recall_for_customer(alex, "email sync issue again", conversation_id="conv_session_2")
    assert rec.status == "retrieved"
    assert len(rec.items) == 1
    assert "Email sync stopped" in rec.items[0].text
    assert all(item.metadata.get("customer_id") == alex["id"] for item in rec.items)


def test_seeded_demo_memory_is_explicitly_labeled(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, with_key=True)
    db = Database(cfg.sqlite_db_path)
    cust_svc = CustomerService(db)
    cust_svc.ensure_initialized()
    priya = cust_svc.get_customer("cust_priya_sharma")
    assert priya is not None

    mock_client = MagicMock()
    mock_client.create_bank.return_value = SimpleNamespace(bank_id=priya["bank_id"])
    mock_client.retain.return_value = SimpleNamespace(success=True, bank_id=priya["bank_id"], items_count=1)

    hs = HindsightService(cfg)
    hs._client = mock_client
    ms = MemoryService(hs, db)

    res = ms.seed_demo_memory_for_customer(priya)
    assert res.status == "stored"
    call_kwargs = mock_client.retain.call_args.kwargs
    assert "[Seeded demonstration memory]" in call_kwargs["content"]
    assert "seeded_demo_memory" in call_kwargs["tags"]

    events = db.list_memory_events(customer_id=priya["id"])
    assert events[0]["is_seeded_demo"] is True


def test_error_classification_does_not_misclassify_aiohttp_runtime_error() -> None:
    from src.hindsight_service import _classify_error

    state, msg = _classify_error(RuntimeError("Timeout context manager should be used inside a task"))
    assert state == "unavailable"
    assert "runtime error" in msg.lower()
    assert "request timed out" not in msg.lower()

    t_state, t_msg = _classify_error(TimeoutError("timed out"))
    assert t_state == "unavailable"
    assert "timed out" in t_msg.lower()


def test_reflect_handles_reflect_based_on_object(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path, with_key=True)
    hs = HindsightService(cfg)
    mock_client = MagicMock()
    mock_client.reflect.return_value = SimpleNamespace(
        text="Customer prefers short instructions.",
        based_on=SimpleNamespace(memories=["m1", "m2"], mental_models=[], directives=[]),
    )
    hs._client = mock_client

    res = hs.reflect_on_customer("supportmind-cust-alex-morgan", "preferences?")
    assert res.status == "success"
    assert res.based_on_count == 2
    assert "short instructions" in res.text


