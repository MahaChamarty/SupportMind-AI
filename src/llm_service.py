"""Groq LLM integration using the official groq Python SDK."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from groq import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    Groq,
    RateLimitError,
)

from src.config import AppConfig

logger = logging.getLogger("supportmind.llm")


@dataclass
class GroqStatus:
    """Verified connectivity and model availability state for Groq."""

    configured: bool
    connected: bool
    model_available: bool
    active_model: str
    state: str  # 'connected' | 'unconfigured' | 'auth_error' | 'model_unavailable' | 'unavailable'
    message: str
    available_models: List[str] = field(default_factory=list)


@dataclass
class LLMCompletionResult:
    """Structured result from a Groq chat completion call."""

    success: bool
    content: str
    model: str
    error_message: Optional[str] = None
    usage: Dict[str, int] = field(default_factory=dict)


class LLMService:
    """Service wrapping Groq chat completions and model verification."""

    def __init__(self, config: AppConfig) -> None:
        self.config = config
        self._client: Optional[Groq] = None

    def is_configured(self) -> bool:
        return self.config.has_groq_key

    def _get_client(self) -> Groq:
        if not self.is_configured():
            raise RuntimeError("GROQ_API_KEY is not configured.")
        if self._client is None:
            self._client = Groq(
                api_key=self.config.groq_api_key,
                timeout=self.config.request_timeout_seconds,
                max_retries=2,
            )
        return self._client

    def verify_connection(self) -> GroqStatus:
        """Verify Groq API key and check that the configured model is available."""
        if not self.is_configured():
            return GroqStatus(
                configured=False,
                connected=False,
                model_available=False,
                active_model=self.config.groq_model,
                state="unconfigured",
                message="Missing configuration: GROQ_API_KEY",
            )

        try:
            client = self._get_client()
            models_resp = client.models.list()
            model_ids = sorted(
                [str(m.id) for m in (getattr(models_resp, "data", None) or []) if getattr(m, "id", None)]
            )
            is_available = self.config.groq_model in model_ids
            if not is_available:
                return GroqStatus(
                    configured=True,
                    connected=True,
                    model_available=False,
                    active_model=self.config.groq_model,
                    state="model_unavailable",
                    message=(
                        f"Groq API connected, but configured model '{self.config.groq_model}' "
                        "was not found in available models."
                    ),
                    available_models=model_ids,
                )
            return GroqStatus(
                configured=True,
                connected=True,
                model_available=True,
                active_model=self.config.groq_model,
                state="connected",
                message=f"Connected to Groq API ({self.config.groq_model} verified)",
                available_models=model_ids,
            )
        except AuthenticationError:
            logger.warning("Groq authentication failed.")
            return GroqStatus(
                configured=True,
                connected=False,
                model_available=False,
                active_model=self.config.groq_model,
                state="auth_error",
                message="Groq authentication failed. Verify GROQ_API_KEY.",
            )
        except RateLimitError:
            return GroqStatus(
                configured=True,
                connected=False,
                model_available=False,
                active_model=self.config.groq_model,
                state="unavailable",
                message="Groq rate limit reached while verifying connection.",
            )
        except (APITimeoutError, APIConnectionError):
            return GroqStatus(
                configured=True,
                connected=False,
                model_available=False,
                active_model=self.config.groq_model,
                state="unavailable",
                message="Unable to reach Groq API (connection or timeout error).",
            )
        except APIStatusError as exc:
            return GroqStatus(
                configured=True,
                connected=False,
                model_available=False,
                active_model=self.config.groq_model,
                state="unavailable",
                message=f"Groq API returned status {exc.status_code}.",
            )
        except Exception as exc:
            logger.error("Unexpected Groq verification error: %s", exc)
            return GroqStatus(
                configured=True,
                connected=False,
                model_available=False,
                active_model=self.config.groq_model,
                state="unavailable",
                message="Unexpected error verifying Groq API connection.",
            )

    def generate_completion(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 1200,
    ) -> LLMCompletionResult:
        """Generate a chat completion using the configured Groq model."""
        if not self.is_configured():
            return LLMCompletionResult(
                success=False,
                content="",
                model=self.config.groq_model,
                error_message="GROQ_API_KEY is not configured. Add it to your .env file.",
            )

        try:
            client = self._get_client()
            response = client.chat.completions.create(
                model=self.config.groq_model,
                messages=messages,  # type: ignore[arg-type]
                temperature=temperature,
                max_tokens=max_tokens,
            )
            choices = getattr(response, "choices", None) or []
            if not choices or not getattr(choices[0], "message", None):
                return LLMCompletionResult(
                    success=False,
                    content="",
                    model=self.config.groq_model,
                    error_message="Groq returned a malformed response with no completion choices.",
                )
            text = str(choices[0].message.content or "").strip()
            if not text:
                return LLMCompletionResult(
                    success=False,
                    content="",
                    model=self.config.groq_model,
                    error_message="Groq returned an empty response.",
                )
            usage_obj = getattr(response, "usage", None)
            usage: Dict[str, int] = {}
            if usage_obj:
                usage = {
                    "prompt_tokens": int(getattr(usage_obj, "prompt_tokens", 0) or 0),
                    "completion_tokens": int(getattr(usage_obj, "completion_tokens", 0) or 0),
                    "total_tokens": int(getattr(usage_obj, "total_tokens", 0) or 0),
                }
            return LLMCompletionResult(
                success=True,
                content=text,
                model=self.config.groq_model,
                usage=usage,
            )
        except AuthenticationError:
            return LLMCompletionResult(
                success=False,
                content="",
                model=self.config.groq_model,
                error_message="Groq authentication failed. Please check your GROQ_API_KEY.",
            )
        except RateLimitError:
            return LLMCompletionResult(
                success=False,
                content="",
                model=self.config.groq_model,
                error_message="Groq rate limit exceeded. Please wait a few seconds and try again.",
            )
        except APITimeoutError:
            return LLMCompletionResult(
                success=False,
                content="",
                model=self.config.groq_model,
                error_message="Groq API request timed out. Please retry.",
            )
        except APIConnectionError:
            return LLMCompletionResult(
                success=False,
                content="",
                model=self.config.groq_model,
                error_message="Could not connect to Groq API. Check your internet connection.",
            )
        except APIStatusError as exc:
            return LLMCompletionResult(
                success=False,
                content="",
                model=self.config.groq_model,
                error_message=(
                    f"Groq API error (HTTP {exc.status_code}). "
                    f"Verify that model '{self.config.groq_model}' is available on your account."
                ),
            )
        except Exception as exc:
            logger.error("Unexpected Groq completion error: %s", exc)
            return LLMCompletionResult(
                success=False,
                content="",
                model=self.config.groq_model,
                error_message="Unexpected error communicating with Groq API.",
            )
