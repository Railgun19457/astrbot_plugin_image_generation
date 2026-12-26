"""Session model selection and generator lookup."""

from __future__ import annotations

from ..adapters.generator import ImageGenerator, ImageGeneratorPool
from ..routing.catalog import (
    resolve_choice,
)
from ..shared.logging import (
    log_prefix,
)
from ..shared.types import AdapterConfig
from ..tasks.models import (
    GenerationTaskCreationError,
)

LOG = log_prefix("Routing")


class SessionRoutingMixin:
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
        explicit = str(explicit_model or "").strip()
        if explicit:
            cfg = self.config_manager.resolve_adapter_config(
                explicit,
                fallback_to_default=False,
                require_listed_model=False,
            )
            if cfg is not None:
                return ImageGeneratorPool.model_key(cfg), cfg

        session_override = self.session_model_store.get(unified_msg_origin)
        if session_override:
            cfg = self.config_manager.resolve_adapter_config(
                session_override,
                fallback_to_default=False,
                require_listed_model=True,
            )
            if cfg is not None:
                return ImageGeneratorPool.model_key(cfg), cfg

        default_cfg = self.config_manager.adapter_config
        if default_cfg is None:
            return "", None
        return ImageGeneratorPool.model_key(default_cfg), default_cfg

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
        return self.config_manager.available_models, effective_model, global_model

    def prepare_generation_model(
        self,
        unified_msg_origin: str | None = None,
        *,
        requested_model: str | None = None,
    ) -> tuple[ImageGenerator, str]:
        """Select a generator for a new request and validate its credentials.

        An explicit request must match a selectable model. An omitted model uses
        the current session binding or the global default.

        Raises:
            GenerationTaskCreationError: If the model, adapter or API key is unavailable.
        """
        model = str(requested_model or "").strip()
        model = resolve_choice(self.config_manager.catalog, model)
        if model and model not in self.config_manager.available_models:
            raise GenerationTaskCreationError(
                "model_not_found", f"未知生图模型: {model}"
            )
        generator, model_key = self.get_generator_for_session(
            unified_msg_origin, explicit_model=model
        )
        if model and model != model_key:
            raise GenerationTaskCreationError(
                "model_not_found", "模型解析不一致，请检查供应商名称"
            )
        if not generator or not generator.adapter:
            raise GenerationTaskCreationError(
                "generator_not_initialized", "生图生成器未初始化"
            )
        if not self._generator_has_required_api_key(generator):
            raise GenerationTaskCreationError(
                "api_key_missing", "未配置 API Key，无法生成图片"
            )
        return generator, model_key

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
        if normalized_model not in self.config_manager.available_models:
            raise ValueError(f"未知模型: {normalized_model}")
        self.session_model_store.set(umo, normalized_model)
        return normalized_model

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
        generator, _ = self.get_generator_for_session(
            unified_msg_origin,
            explicit_model=explicit_model,
        )
        return self._generator_has_required_api_key(generator)

    @staticmethod
    def _generator_has_required_api_key(generator: ImageGenerator | None) -> bool:
        adapter = generator.adapter if generator else None
        if not bool(getattr(adapter, "requires_api_key", True)):
            return True
        adapter_config = generator.adapter_config if generator else None
        return bool(adapter_config and adapter_config.api_keys)
