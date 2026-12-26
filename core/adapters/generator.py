from __future__ import annotations

from typing import Any

from astrbot.api import logger

from ..generation.image_utils import convert_images_batch
from ..shared.logging import format_cn_log_fields, log_prefix, safe_log_text
from ..shared.types import (
    AdapterConfig,
    AdapterType,
    GenerationRequest,
    GenerationResult,
    ImageData,
)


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
    from ...adapter import (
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

    async def generate(self, request: GenerationRequest) -> GenerationResult:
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
        request: GenerationRequest,
        *,
        images: list[ImageData],
    ) -> GenerationRequest:
        """Build a request with already converted reference images."""
        return GenerationRequest(
            prompt=request.prompt,
            negative_prompt=request.negative_prompt,
            reference_mode=request.reference_mode,
            outfit_reference_count=request.outfit_reference_count,
            outfit_reference_strength=request.outfit_reference_strength,
            images=images,
            aspect_ratio=request.aspect_ratio,
            resolution=request.resolution,
            target_canvas=request.target_canvas,
            size_sources=dict(request.size_sources or {}),
            task_id=request.task_id,
            batch_index=request.batch_index,
            batch_count=request.batch_count,
            retry_status_callback=request.retry_status_callback,
            gif_requested=request.gif_requested,
        )

    async def generate_preconverted(
        self,
        request: GenerationRequest,
        *,
        images: list[ImageData],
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
            return await self.adapter.generate(patched_request)
        except Exception as exc:  # noqa: BLE001
            logger.error(
                f"{log_prefix('Generator', request.task_id)} 生成失败: {safe_log_text(exc, 200)}",
                exc_info=True,
            )
            return GenerationResult(images=None, error=str(exc))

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

    def detach_all(self) -> None:
        """Detach active cached generators after a configuration reload.

        Detached generators stay open for in-flight tasks and are closed on
        plugin shutdown via ``close_all()``.
        """
        if not self._generators:
            return
        self._retired.extend(self._generators.values())
        self._generators.clear()

    async def close_all(self) -> None:
        """Close every active and retired generator owned by the pool."""
        generators = [*self._generators.values(), *self._retired]
        self._generators.clear()
        self._retired.clear()
        for generator in generators:
            try:
                await generator.close()
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    f"{log_prefix('Generator')} 关闭旧适配器实例失败: {safe_log_text(exc, 160)}"
                )
