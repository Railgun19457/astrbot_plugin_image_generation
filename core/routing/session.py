"""Session model selection and generator lookup."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..config.manager import ConfigManager
    from ..config.session_models import SessionModelStore


from ..adapters.generator import ImageGenerator, ImageGeneratorPool
from ..config.bindings import resolve_binding
from ..shared.logging import (
    log_prefix,
)
from ..shared.types import AdapterConfig
from ..tasks.models import (
    GenerationTaskCreationError,
)
from .auto.validation import PREFIX
from .catalog import (
    AUTO,
    channels,
)
from .policy import route_id
from .requirements import RequestRequirements

LOG = log_prefix("Routing")


@dataclass
class SessionRouter:
    config_manager: ConfigManager
    session_model_store: SessionModelStore
    generator_pool: ImageGeneratorPool

    def select_binding(self, scope, explicit=None, template=None):
        """Select a binding before capability checks and automatic routing."""
        if explicit:
            return explicit, "explicit"
        if template:
            return template, "template"
        bound = self.session_model_store.get(scope)
        if bound:
            return bound, "session"
        return self.config_manager.default_choice, "default"

    def resolve_session_model(
        self,
        unified_msg_origin: str | None = None,
        *,
        explicit_model: str | None = None,
    ) -> tuple[str, AdapterConfig | None]:
        """Resolve the effective `provider/model` and adapter config for a session.

        Resolution priority: explicit model > per-session override > global default.

        Args:
            unified_msg_origin: Optional session UMO.
            explicit_model: Optional explicit `provider/model` override.

        Returns:
            A `(model_key, adapter_config)` tuple.
        """
        choice, _ = self.select_binding(
            unified_msg_origin, str(explicit_model or "").strip()
        )
        manager = self.config_manager
        if choice.startswith(PREFIX):
            return choice, None
        if choice.casefold() in AUTO:
            return PREFIX + route_id(manager, choice), None
        cfg = manager.resolve_adapter_config(choice, fallback_to_default=not choice)
        if cfg is None:
            return choice, None
        return ImageGeneratorPool.model_key(cfg), cfg

    def get_generator_for_session(
        self,
        unified_msg_origin: str | None = None,
        *,
        explicit_model: str | None = None,
    ) -> tuple[ImageGenerator | None, str]:
        """Return a pooled generator and canonical model key for one session."""
        model_key, adapter_config = self.resolve_session_model(
            unified_msg_origin,
            explicit_model=explicit_model,
        )
        if adapter_config is None:
            return None, ""
        return self.generator_pool.get_or_create(adapter_config), model_key

    def get_generation_models(
        self, unified_msg_origin: str | None = None
    ) -> tuple[list[str], str, str]:
        """Return the selectable models, effective session model and global default."""
        global_model, _ = self.resolve_session_model()
        effective_model = global_model
        if unified_msg_origin:
            effective_model, _ = self.resolve_session_model(unified_msg_origin)
        return self.config_manager.choices, effective_model, global_model

    def prepare_generation_model(
        self,
        unified_msg_origin: str | None = None,
        *,
        requested_model: str | None = None,
        requirements: RequestRequirements | None = None,
    ) -> tuple[ImageGenerator, str]:
        """Select a generator for a new request and validate its credentials.

        An explicit request must match a selectable model. An omitted model uses
        the current session binding or the global default.

        Raises:
            GenerationTaskCreationError: If the model, adapter or API key is unavailable.
        """
        model = str(requested_model or "").strip()
        catalog = self.config_manager.catalog
        try:
            keys = channels(catalog, model) if model else [""]
        except ValueError as exc:
            raise GenerationTaskCreationError("model_not_found", str(exc)) from exc
        reason = f"未知生图模型: {model}"
        code = "model_not_found"
        for key in keys:
            if key and key not in self.config_manager.available_models:
                continue
            if key and requirements is not None:
                mismatch = requirements.incompatible(catalog[key])
                if mismatch:
                    reason = mismatch
                    continue
            generator, model_key = self.get_generator_for_session(
                unified_msg_origin, explicit_model=key
            )
            if key and key != model_key:
                continue
            if not generator or not generator.adapter:
                code, reason = "generator_not_initialized", "生图生成器未初始化"
                continue
            if not self.generator_has_required_api_key(generator):
                code, reason = "api_key_missing", "未配置 API Key，无法生成图片"
                continue
            return generator, model_key
        raise GenerationTaskCreationError(code, reason)

    def set_session_model(self, unified_msg_origin: str, model: str) -> str:
        """Bind a session UMO to a configured model without changing global default.

        Args:
            unified_msg_origin: Target session UMO.
            model: Model identifier in `provider/model` form.

        Returns:
            Canonical bound model string.

        Raises:
            ValueError: When `unified_msg_origin` is empty or `model` is unknown.
        """
        umo = str(unified_msg_origin or "").strip()
        normalized_model = str(model or "").strip()
        if not umo:
            raise ValueError("缺少会话 UMO")
        if not normalized_model:
            self.session_model_store.delete(umo)
            return ""
        resolved = resolve_binding(
            self.config_manager.catalog, self.config_manager.routes, normalized_model
        )
        if not resolved:
            raise ValueError(f"未知模型: {normalized_model}")
        self.session_model_store.set(umo, resolved)
        return resolved

    def reset_session_model(self, unified_msg_origin: str) -> bool:
        """Remove a session's model override so it follows the global default."""
        return self.session_model_store.delete(unified_msg_origin)

    def has_required_api_key(
        self,
        unified_msg_origin: str | None = None,
        *,
        explicit_model: str | None = None,
    ) -> bool:
        """Return whether the resolved adapter has all required credentials."""
        key, _ = self.resolve_session_model(
            unified_msg_origin, explicit_model=explicit_model
        )
        if key.startswith("@route/"):
            return key in self.config_manager.route_options and any(
                p["enabled"] and not p.get("_unavailable")
                for p in self.config_manager.catalog.values()
            )
        generator, _ = self.get_generator_for_session(
            unified_msg_origin,
            explicit_model=explicit_model,
        )
        return self.generator_has_required_api_key(generator)

    @staticmethod
    def generator_has_required_api_key(generator: ImageGenerator | None) -> bool:
        adapter = generator.adapter if generator else None
        if not bool(getattr(adapter, "requires_api_key", True)):
            return True
        adapter_config = generator.adapter_config if generator else None
        return bool(adapter_config and adapter_config.api_keys)
