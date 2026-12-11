"""Public API result models."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class PublicAPIResultCode(str, Enum):
    """Stable result codes returned by the inter-plugin public API."""

    ACCEPTED = "accepted"
    GENERATOR_NOT_INITIALIZED = "generator_not_initialized"
    API_KEY_MISSING = "api_key_missing"
    TEMPLATE_NOT_FOUND = "template_not_found"
    EMPTY_PROMPT = "empty_prompt"
    RATE_LIMITED = "rate_limited"
    PROMPT_BLOCKED = "prompt_blocked"
    QUEUE_FULL = "queue_full"
    MODEL_NOT_FOUND = "model_not_found"
    INVALID_REFERENCE_IMAGE = "invalid_reference_image"
    REJECTED = "rejected"
    TASK_MANAGER_CLOSED = "task_manager_closed"
    TASK_ID_CONFLICT = "task_id_conflict"
    CANCEL_REQUESTED = "cancel_requested"
    CANCEL_FAILED = "cancel_failed"
    NOT_FOUND = "not_found"
    TIMEOUT = "timeout"
    SUCCEEDED = "succeeded"
    NO_RESULT = "no_result"
    FAILED = "failed"
    CANCELLING = "cancelling"
    CANCELLED = "cancelled"

    @classmethod
    def from_task_status(cls, status: str) -> PublicAPIResultCode:
        """Map task status values to public API result codes."""
        try:
            return cls(status)
        except ValueError:
            return cls.FAILED


@dataclass(frozen=True)
class ImageGenerationSubmitResult:
    """Result returned after submitting an image generation task."""

    ok: bool
    code: str
    message: str
    task_id: str | None = None
    error: str = ""
