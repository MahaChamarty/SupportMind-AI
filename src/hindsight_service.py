"""Hindsight Cloud / server integration using the official hindsight-client SDK."""

from __future__ import annotations

import asyncio
import concurrent.futures
import logging
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Dict, List, Optional, TypeVar

from hindsight_client import Hindsight

from src.config import AppConfig
from src.database import utc_now_iso

logger = logging.getLogger("supportmind.hindsight")

T = TypeVar("T")


@dataclass
class HindsightStatus:
    """Verified connectivity state for Hindsight."""

    configured: bool
    connected: bool
    state: str  # 'connected' | 'unconfigured' | 'auth_error' | 'unavailable'
    message: str
    api_version: Optional[str] = None


@dataclass
class RecalledMemoryItem:
    """Normalized representation of a recalled Hindsight memory unit."""

    id: str
    text: str
    memory_type: str
    context: str = ""
    mentioned_at: Optional[str] = None
    occurred_start: Optional[str] = None
    tags: List[str] = field(default_factory=list)
    metadata: Dict[str, str] = field(default_factory=dict)
    scores: Dict[str, Any] = field(default_factory=dict)
    is_seeded_demo: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "memory_type": self.memory_type,
            "context": self.context,
            "mentioned_at": self.mentioned_at,
            "occurred_start": self.occurred_start,
            "tags": self.tags,
            "metadata": self.metadata,
            "scores": self.scores,
            "is_seeded_demo": self.is_seeded_demo,
        }


@dataclass
class RecallResultBundle:
    """Outcome of a Hindsight recall call."""

    status: str  # 'retrieved' | 'not_found' | 'failed' | 'unconfigured'
    items: List[RecalledMemoryItem]
    bank_id: str
    query: str
    error_message: Optional[str] = None


@dataclass
class RetainResultBundle:
    """Outcome of a Hindsight retain call."""

    status: str  # 'stored' | 'pending' | 'failed' | 'unconfigured'
    items_count: int
    bank_id: str
    error_message: Optional[str] = None


@dataclass
class ReflectResultBundle:
    """Outcome of a Hindsight reflect call."""

    status: str  # 'success' | 'empty' | 'failed' | 'unconfigured'
    text: str
    based_on_count: int
    bank_id: str
    error_message: Optional[str] = None


def _extract_http_status(exc: Exception) -> Optional[int]:
    """Safely extract HTTP status code from SDK exceptions if present."""
    for attr in ("status", "status_code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    return None


def _classify_error(exc: Exception) -> tuple[str, str]:
    """Classify an exception into a safe, accurate, user-readable state and message."""
    http_status = _extract_http_status(exc)
    exc_type = type(exc).__name__
    raw = str(exc)
    lower = raw.lower()

    if http_status in (401, 403) or any(
        code in lower for code in ("401", "403", "unauthorized", "forbidden", "invalid api key")
    ):
        return "auth_error", "Hindsight authentication failed. Verify HINDSIGHT_API_KEY."

    if http_status == 429 or "429" in lower or "rate limit" in lower:
        return "unavailable", "Hindsight rate limit reached (HTTP 429). Please retry shortly."

    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)) or "servertimeouterror" in exc_type.lower() or "timed out" in lower:
        return "unavailable", "Hindsight request timed out. Check network connectivity or service health."

    if any(tok in lower for tok in ("clientconnectorerror", "cannot connect to host", "connection refused", "name or service", "dns")):
        return "unavailable", "Hindsight service is currently unreachable."

    if http_status is not None and http_status >= 500:
        return "unavailable", f"Hindsight server returned HTTP {http_status}."

    if isinstance(exc, RuntimeError):
        return "unavailable", f"Hindsight runtime error ({exc_type}): {raw[:200]}"

    status_note = f" (HTTP {http_status})" if http_status else ""
    return "unavailable", f"Hindsight error [{exc_type}]{status_note}: {raw[:200]}"


def _is_not_found_error(exc: Exception) -> bool:
    http_status = _extract_http_status(exc)
    if http_status == 404:
        return True
    lower = str(exc).lower()
    return "404" in lower or "not found" in lower


class HindsightService:
    """Thread-safe wrapper around official hindsight_client.Hindsight.

    Creates and closes an async Hindsight client per operation inside an isolated
    event loop so aiohttp.ClientSession instances are never shared across Streamlit
    ScriptRunner threads or closed loops.
    """

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        # Optional sync client override strictly for unit testing with mocks
        self._client: Optional[Any] = None
        self._ensured_banks: set[str] = set()
        self._lock = threading.RLock()

    def is_configured(self) -> bool:
        if not self.config.has_hindsight_url:
            return False
        if self.config.is_hindsight_cloud and not self.config.has_hindsight_key:
            return False
        return True

    def _run_async_client(
        self,
        coro_fn: Callable[[Hindsight], Awaitable[T]],
        max_attempts: int = 2,
    ) -> T:
        """Execute an async Hindsight operation in an isolated event loop and close cleanly."""

        async def _runner() -> T:
            client = Hindsight(
                base_url=self.config.hindsight_base_url,
                api_key=self.config.hindsight_api_key or None,
                timeout=self.config.request_timeout_seconds,
                max_attempts=max_attempts,
            )
            try:
                return await coro_fn(client)
            finally:
                await client.aclose()

        try:
            asyncio.get_running_loop()
            # Already inside a running loop (e.g. pytest-anyio); execute in a worker thread
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                return pool.submit(asyncio.run, _runner()).result()
        except RuntimeError:
            return asyncio.run(_runner())

    def verify_connection(self, probe_bank_id: Optional[str] = None) -> HindsightStatus:
        """Verify real Hindsight connectivity (and auth when probing a bank)."""
        if not self.is_configured():
            missing = []
            if not self.config.has_hindsight_url:
                missing.append("HINDSIGHT_BASE_URL")
            if self.config.is_hindsight_cloud and not self.config.has_hindsight_key:
                missing.append("HINDSIGHT_API_KEY")
            return HindsightStatus(
                configured=False,
                connected=False,
                state="unconfigured",
                message=f"Missing configuration: {', '.join(missing)}",
            )

        try:
            if self._client is not None:
                version_resp = self._client.get_version()
                if probe_bank_id:
                    try:
                        self._client.get_bank_config(bank_id=probe_bank_id)
                    except Exception as bank_exc:
                        if not _is_not_found_error(bank_exc):
                            raise
            else:
                async def _probe(client: Hindsight):
                    ver = await client.aget_version()
                    if probe_bank_id:
                        try:
                            await client.aget_bank_config(bank_id=probe_bank_id)
                        except Exception as bank_exc:
                            if not _is_not_found_error(bank_exc):
                                raise
                    return ver

                version_resp = self._run_async_client(_probe, max_attempts=2)

            api_version = getattr(version_resp, "api_version", None)
            return HindsightStatus(
                configured=True,
                connected=True,
                state="connected",
                message=(
                    f"Connected to Hindsight ({self.config.hindsight_base_url})"
                    + (f" — API v{api_version}" if api_version else "")
                ),
                api_version=api_version,
            )
        except Exception as exc:
            state, msg = _classify_error(exc)
            logger.warning("Hindsight verification failed (%s): %s", state, msg)
            return HindsightStatus(
                configured=True,
                connected=False,
                state=state,
                message=msg,
            )

    def ensure_customer_bank(
        self, bank_id: str, customer_name: str, product_name: str, force: bool = False
    ) -> tuple[bool, Optional[str]]:
        """Create or update the customer's stable Hindsight memory bank."""
        if not self.is_configured():
            return False, "Hindsight is not configured."

        with self._lock:
            if not force and bank_id in self._ensured_banks:
                return True, None

        bank_kwargs: Dict[str, Any] = {
            "bank_id": bank_id,
            "name": f"SupportMind — {customer_name}",
            "retain_mission": (
                f"Extract persistent customer support memories for {customer_name} "
                f"using {product_name}: reported issues, troubleshooting steps attempted, "
                "explicitly confirmed vs unconfirmed resolutions, environment context, "
                "and explicitly stated communication preferences."
            ),
            "reflect_mission": (
                f"Synthesize verified support history, recurring issues, confirmed resolutions, "
                f"and communication preferences for {customer_name} strictly from stored memories."
            ),
            "enable_observations": True,
            "observations_mission": (
                "Consolidate recurring customer issues, verified preferences, and confirmed "
                "resolution patterns without fabricating unconfirmed outcomes."
            ),
        }

        try:
            t0 = time.perf_counter()
            if self._client is not None:
                self._client.create_bank(**bank_kwargs)
            else:
                self._run_async_client(
                    lambda client: client.acreate_bank(**bank_kwargs),
                    max_attempts=1,
                )
            logger.info("Ensured Hindsight bank %s in %.2fs", bank_id, time.perf_counter() - t0)
            with self._lock:
                self._ensured_banks.add(bank_id)
            return True, None
        except Exception as exc:
            _, msg = _classify_error(exc)
            logger.warning("Failed to ensure bank %s: %s", bank_id, msg)
            return False, msg

    def recall_customer_memory(
        self,
        bank_id: str,
        query: str,
        customer_id: str,
        max_tokens: int = 2048,
    ) -> RecallResultBundle:
        """Recall relevant memories for a specific customer bank using Hindsight."""
        if not self.is_configured():
            return RecallResultBundle(
                status="unconfigured",
                items=[],
                bank_id=bank_id,
                query=query,
                error_message="Hindsight credentials are not configured.",
            )

        recall_kwargs: Dict[str, Any] = {
            "bank_id": bank_id,
            "query": query,
            "types": ["world", "experience", "observation"],
            "max_tokens": max_tokens,
            "budget": "mid",
        }

        try:
            t0 = time.perf_counter()
            if self._client is not None:
                response = self._client.recall(**recall_kwargs)
            else:
                response = self._run_async_client(
                    lambda client: client.arecall(**recall_kwargs),
                    max_attempts=2,
                )
            logger.info("Hindsight recall for %s completed in %.2fs", bank_id, time.perf_counter() - t0)

            raw_results = getattr(response, "results", None) or []
            items: List[RecalledMemoryItem] = []
            for raw in raw_results:
                metadata = dict(getattr(raw, "metadata", None) or {})
                # Strict customer isolation guard: discard any item tagged to a different customer
                meta_cust = metadata.get("customer_id")
                if meta_cust and meta_cust != customer_id:
                    logger.warning(
                        "Discarded recalled memory %s belonging to %s while querying %s",
                        getattr(raw, "id", "unknown"),
                        meta_cust,
                        customer_id,
                    )
                    continue

                tags = list(getattr(raw, "tags", None) or [])
                text = str(getattr(raw, "text", "") or "").strip()
                if not text:
                    continue
                is_seeded = (
                    "seeded_demo_memory" in tags
                    or "[Seeded demonstration memory]" in text
                    or metadata.get("is_seeded_demo") == "true"
                )
                mentioned_at = getattr(raw, "mentioned_at", None)
                occurred_start = getattr(raw, "occurred_start", None)
                items.append(
                    RecalledMemoryItem(
                        id=str(getattr(raw, "id", "")),
                        text=text,
                        memory_type=str(getattr(raw, "type", "experience") or "experience"),
                        context=str(getattr(raw, "context", "") or ""),
                        mentioned_at=str(mentioned_at) if mentioned_at else None,
                        occurred_start=str(occurred_start) if occurred_start else None,
                        tags=tags,
                        metadata=metadata,
                        scores=dict(getattr(raw, "scores", None) or {}),
                        is_seeded_demo=is_seeded,
                    )
                )

            status = "retrieved" if items else "not_found"
            return RecallResultBundle(
                status=status,
                items=items,
                bank_id=bank_id,
                query=query,
            )
        except Exception as exc:
            if _is_not_found_error(exc):
                return RecallResultBundle(
                    status="not_found",
                    items=[],
                    bank_id=bank_id,
                    query=query,
                )
            _, msg = _classify_error(exc)
            logger.error("Hindsight recall failed for bank %s: %s", bank_id, msg)
            return RecallResultBundle(
                status="failed",
                items=[],
                bank_id=bank_id,
                query=query,
                error_message=msg,
            )

    def retain_customer_memory(
        self,
        bank_id: str,
        content: str,
        context: str,
        metadata: Dict[str, str],
        tags: List[str],
        document_id: Optional[str] = None,
    ) -> RetainResultBundle:
        """Store a new support memory unit in Hindsight (never blindly retried)."""
        if not self.is_configured():
            return RetainResultBundle(
                status="unconfigured",
                items_count=0,
                bank_id=bank_id,
                error_message="Hindsight credentials are not configured.",
            )

        retain_kwargs: Dict[str, Any] = {
            "bank_id": bank_id,
            "content": content,
            "timestamp": utc_now_iso(),
            "context": context,
            "document_id": document_id,
            "metadata": metadata,
            "tags": tags,
            "retain_async": False,
        }

        try:
            t0 = time.perf_counter()
            if self._client is not None:
                resp = self._client.retain(**retain_kwargs)
            else:
                # max_attempts=1: never blindly retry non-idempotent writes
                resp = self._run_async_client(
                    lambda client: client.aretain(**retain_kwargs),
                    max_attempts=1,
                )
            logger.info("Hindsight retain for %s completed in %.2fs", bank_id, time.perf_counter() - t0)

            if not getattr(resp, "success", False):
                return RetainResultBundle(
                    status="failed",
                    items_count=0,
                    bank_id=bank_id,
                    error_message="Hindsight retain returned success=False.",
                )
            if getattr(resp, "var_async", False):
                return RetainResultBundle(
                    status="pending",
                    items_count=int(getattr(resp, "items_count", 1) or 1),
                    bank_id=bank_id,
                )
            return RetainResultBundle(
                status="stored",
                items_count=int(getattr(resp, "items_count", 1) or 1),
                bank_id=bank_id,
            )
        except Exception as exc:
            _, msg = _classify_error(exc)
            logger.error("Hindsight retain failed for bank %s: %s", bank_id, msg)
            return RetainResultBundle(
                status="failed",
                items_count=0,
                bank_id=bank_id,
                error_message=msg,
            )

    def reflect_on_customer(
        self,
        bank_id: str,
        query: str,
        context: Optional[str] = None,
    ) -> ReflectResultBundle:
        """Synthesize insights over a customer's Hindsight memory bank using reflect."""
        if not self.is_configured():
            return ReflectResultBundle(
                status="unconfigured",
                text="",
                based_on_count=0,
                bank_id=bank_id,
                error_message="Hindsight credentials are not configured.",
            )

        reflect_kwargs: Dict[str, Any] = {
            "bank_id": bank_id,
            "query": query,
            "budget": "low",
            "context": context,
            "include_facts": True,
        }

        try:
            t0 = time.perf_counter()
            if self._client is not None:
                resp = self._client.reflect(**reflect_kwargs)
            else:
                resp = self._run_async_client(
                    lambda client: client.areflect(**reflect_kwargs),
                    max_attempts=2,
                )
            logger.info("Hindsight reflect for %s completed in %.2fs", bank_id, time.perf_counter() - t0)

            text = str(getattr(resp, "text", "") or "").strip()
            based_on = getattr(resp, "based_on", None)
            if based_on is None:
                based_on_count = 0
            elif isinstance(based_on, (list, tuple)):
                based_on_count = len(based_on)
            else:
                based_on_count = (
                    len(getattr(based_on, "memories", None) or [])
                    + len(getattr(based_on, "mental_models", None) or [])
                    + len(getattr(based_on, "directives", None) or [])
                )
            if not text:
                return ReflectResultBundle(
                    status="empty",
                    text="",
                    based_on_count=based_on_count,
                    bank_id=bank_id,
                )
            return ReflectResultBundle(
                status="success",
                text=text,
                based_on_count=based_on_count,
                bank_id=bank_id,
            )
        except Exception as exc:
            if _is_not_found_error(exc):
                return ReflectResultBundle(
                    status="empty",
                    text="",
                    based_on_count=0,
                    bank_id=bank_id,
                )
            _, msg = _classify_error(exc)
            logger.warning("Hindsight reflect failed for bank %s: %s", bank_id, msg)
            return ReflectResultBundle(
                status="failed",
                text="",
                based_on_count=0,
                bank_id=bank_id,
                error_message=msg,
            )

    def list_customer_memories(
        self, bank_id: str, customer_id: str, limit: int = 50
    ) -> tuple[str, List[RecalledMemoryItem], Optional[str]]:
        """List stored memory units for a customer's bank for UI inspection."""
        if not self.is_configured():
            return "unconfigured", [], "Hindsight credentials are not configured."

        try:
            if self._client is not None:
                resp = self._client.list_memories(bank_id=bank_id, limit=limit, state="valid")
            else:
                resp = self._run_async_client(
                    lambda client: client.alist_memories(bank_id=bank_id, limit=limit, state="valid"),
                    max_attempts=2,
                )

            raw_items = getattr(resp, "items", None) or []
            items: List[RecalledMemoryItem] = []
            for raw in raw_items:
                metadata = dict(getattr(raw, "metadata", None) or {})
                meta_cust = metadata.get("customer_id")
                if meta_cust and meta_cust != customer_id:
                    continue
                tags = list(getattr(raw, "tags", None) or [])
                text = str(getattr(raw, "text", "") or "").strip()
                if not text:
                    continue
                is_seeded = (
                    "seeded_demo_memory" in tags
                    or "[Seeded demonstration memory]" in text
                    or metadata.get("is_seeded_demo") == "true"
                )
                mentioned_at = getattr(raw, "mentioned_at", None) or getattr(
                    raw, "updated_at", None
                )
                occurred_start = getattr(raw, "occurred_start", None)
                items.append(
                    RecalledMemoryItem(
                        id=str(getattr(raw, "id", "")),
                        text=text,
                        memory_type=str(
                            getattr(raw, "fact_type", "experience") or "experience"
                        ),
                        context=str(getattr(raw, "context", "") or ""),
                        mentioned_at=str(mentioned_at) if mentioned_at else None,
                        occurred_start=str(occurred_start) if occurred_start else None,
                        tags=tags,
                        metadata=metadata,
                        scores={},
                        is_seeded_demo=is_seeded,
                    )
                )
            return ("retrieved" if items else "not_found"), items, None
        except Exception as exc:
            if _is_not_found_error(exc):
                return "not_found", [], None
            _, msg = _classify_error(exc)
            logger.warning("Failed to list memories for bank %s: %s", bank_id, msg)
            return "failed", [], msg
