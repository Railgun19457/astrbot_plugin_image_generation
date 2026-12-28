from __future__ import annotations

from typing import Any

from astrbot.api import logger

from ..generation.image_utils import convert_images_batch
from ..shared.logging import format_cn_log_fields, log_prefix, safe_log_text
from ..shared.types import (
    AdapterConfig,
    AdapterRequest,
    AdapterType,
    GenerationResult,
    ImageData,
)
from .runtime import AttemptRuntime


def create_adapter(config: AdapterConfig, *, oauth_store: Any = None):
    """Create one adapter instance from configuration.

    Args:
        config: Adapter configuration to instantiate.
        oauth_store: Optional standalone Codex OAuth credential store.

    Returns:
        The adapter instance matching `config.type`.

    Raises:
        ValueError: If the configured adapter type is not supported.
    """
    from .providers import (
        AgnesAIAdapter,
        CodexOAuthAdapter,
        CodexResponsesAdapter,
        ComfyUIAdapter,
        CustomHTTPAdapter,
        GeminiAdapter,
        GiteeAIAdapter,
        GrokAdapter,
        ModelScopeAdapter,
        NovelAIAdapter,
        OpenAIAdapter,
        OpenAIChatAdapter,
        SiliconFlowAdapter,
        VolcengineArkAdapter,
    )

    adapter_map: dict[AdapterType, type] = {
        AdapterType.GEMINI: GeminiAdapter,
        AdapterType.OPENAI_CHAT: OpenAIChatAdapter,
        AdapterType.OPENAI: OpenAIAdapter,
        AdapterType.SILICONFLOW: SiliconFlowAdapter,
        AdapterType.VOLCENGINE_ARK: VolcengineArkAdapter,
        AdapterType.GITEE_AI: GiteeAIAdapter,
        AdapterType.AGNES_AI: AgnesAIAdapter,
        AdapterType.GROK: GrokAdapter,
        AdapterType.CODEX_RESPONSES: CodexResponsesAdapter,
        AdapterType.CODEX_OAUTH: CodexOAuthAdapter,
        AdapterType.MODELSCOPE: ModelScopeAdapter,
        AdapterType.CUSTOM_HTTP: CustomHTTPAdapter,
        AdapterType.COMFYUI: ComfyUIAdapter,
        AdapterType.NOVELAI: NovelAIAdapter,
    }

    adapter_cls = adapter_map.get(config.type)
    if not adapter_cls:
        raise ValueError(f"不支持的适配器类型: {config.type}")
    if getattr(adapter_cls, "requires_oauth_store", False):
        return adapter_cls(config, oauth_store=oauth_store)
    return adapter_cls(config)


class ImageGenerator:
    """Adapter orchestrator for dispatching image generation requests."""

    def __init__(self, adapter_config: AdapterConfig, *, oauth_store: Any = None):
        self.adapter_config = adapter_config
        self.adapter = create_adapter(adapter_config, oauth_store=oauth_store)

    async def generate(self, request: AdapterRequest) -> GenerationResult:
        """Generate images for one request."""
        if not self.adapter:
            return GenerationResult(images=None, error="适配器未初始化")

        converted_images = await self.convert_reference_images(request.images)
        return await self.generate_preconverted(request, images=converted_images)

    async def convert_reference_images(
        self, images: list[ImageData]
    ) -> list[ImageData]:
        """Convert reference images into adapter-compatible formats once."""
        if not images:
            return []
        return await convert_images_batch(images)

    def build_generation_request(
        self,
        request: AdapterRequest,
        *,
        images: list[ImageData],
    ) -> AdapterRequest:
        """Build a request with already converted reference images."""
        from dataclasses import replace

        return replace(request, images=images)

    async def generate_preconverted(
        self,
        request: AdapterRequest,
        *,
        images: list[ImageData],
        runtime: AttemptRuntime | None = None,
    ) -> GenerationResult:
        """Generate an image request with preconverted reference images."""
        if not self.adapter:
            return GenerationResult(images=None, error="适配器未初始化")

        patched_request = self.build_generation_request(request, images=images)
        logger.debug(
            f"{log_prefix('Generator', request.task_id)} 分发生图请求: "
            + format_cn_log_fields(
                适配器=self.adapter.__class__.__name__,
                模型=self.adapter.model,
                进度=f"{request.batch_index}/{request.batch_count}",
                参考图=f"{len(images)}张",
                宽高比=request.aspect_ratio,
                分辨率=request.resolution,
            )
        )

        try:
            return await self.adapter.generate(patched_request, runtime=runtime)
        except Exception as exc:
            logger.exception(f"{log_prefix('Generator', request.task_id)} 生成失败")
            return GenerationResult.terminal(str(exc),"submission_unknown")

    async def close(self) -> None:
        """Close the active adapter."""
        if self.adapter:
            await self.adapter.close()


class ImageGeneratorPool:
    """Cache image generators by `provider/model` for concurrent multi-model use."""

    def __init__(self, *, oauth_store: Any = None) -> None:
        """Initialize an empty generator pool."""
        self._oauth_store = oauth_store
        self._generators: dict[str, ImageGenerator] = {}
        self._retired: list[ImageGenerator] = []

    @staticmethod
    def model_key(adapter_config: AdapterConfig) -> str:
        """Return the canonical `provider/model` key for one adapter config."""
        provider_name = adapter_config.name.strip()
        return (
            f"{provider_name}/{adapter_config.model}"
            if provider_name
            else adapter_config.model
        )

    def get_or_create(self, adapter_config: AdapterConfig) -> ImageGenerator:
        """Return a cached generator matching `adapter_config`, creating one if needed.

        Args:
            adapter_config: Target adapter configuration.

        Returns:
            A ready `ImageGenerator` instance bound to the requested model.
        """
        key = self.model_key(adapter_config)
        existing = self._generators.get(key)
        if existing and existing.adapter_config == adapter_config:
            return existing
        if existing is not None:
            # Keep replaced generators open until shutdown so in-flight requests
            # finish cleanly instead of failing with a closed ClientSession.
            self._retired.append(existing)
        generator = ImageGenerator(adapter_config, oauth_store=self._oauth_store)
        self._generators[key] = generator
        return generator

    def invalidate_changed(self, manager):
        """Retain matching adapters. Existing jobs hold their original generator."""
        for key, generator in list(self._generators.items()):
            cfg = manager.resolve_adapter_config(key, fallback_to_default=False)
            if cfg != generator.adapter_config:
                self._retired.append(self._generators.pop(key))

    @property
    def has_retired(self):
        return bool(self._retired)

    async def close_all(self) -> None:
        self._retired.extend(self._generators.values())
        self._generators.clear()
        await self.close_retired()

    async def close_retired(self):
        generators, self._retired = self._retired, []
        for generator in generators:
            try:
                await generator.close()
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    f"{log_prefix('Generator')} 关闭旧适配器实例失败: {safe_log_text(exc, 160)}"
                )
