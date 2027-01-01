"""AstrBot image generation plugin entrypoint."""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star
from astrbot.core.config.astrbot_config import AstrBotConfig
from astrbot.core.star.star_tools import StarTools
from astrbot.core.utils.astrbot_path import get_astrbot_temp_path

from .core.adapters.generator import ImageGenerator, ImageGeneratorPool
from .core.api.service import ImageGenerationServiceImpl
from .core.audit.safety import SafetyAuditor
from .core.commands import generate, models, presets, tasks
from .core.commands.handlers import CommandHelpers
from .core.config.manager import (
    LLM_TOOL_IMAGE_GENERATION,
    LLM_TOOL_PRESET_EDIT,
    LLM_TOOL_PRESET_QUERY,
    LLM_TOOL_TASK_MANAGEMENT,
    ConfigManager,
)
from .core.config.session_models import SessionModelStore
from .core.generation.completion import GenerationCompletion
from .core.generation.context_image_cache import RecentContextImageCache
from .core.generation.executor import GenerationExecutor
from .core.generation.image_processor import (
    ImageProcessor,
    ensure_image_dir,
)
from .core.generation.recovery import GenerationRecovery
from .core.generation.staging import ReferenceStaging
from .core.generation.submission import GenerationService
from .core.llm.management import ImageTaskTool
from .core.llm.templates import PresetEditTool, PresetQueryTool
from .core.llm.tools import (
    ImageGenerationTool,
    ImageModelListTool,
    adjust_tool_parameters,
)
from .core.migrations.runner import migrate
from .core.model_command import image_command
from .core.oauth import CodexOAuthStore
from .core.page import ImageGenerationPageAPI
from .core.routing.session import SessionRouter
from .core.shared.logging import (
    log_prefix,
    mask_sensitive,
    safe_log_text,
)
from .core.shared.nai_artist_store import ArtistCatalogStore
from .core.shared.types import ImageCapability, ImageData
from .core.tasks.manager import TaskManager
from .core.tasks.usage import UsageManager
from .service_protocol import ImageGenerationService

LOG = log_prefix("Plugin")


class ImageGenerationPlugin(Star):
    """Main image generation plugin class."""

    def __init__(self, context: Context, config: AstrBotConfig):
        super().__init__(context)
        self.context = context

        # Store persistent data in the plugin directory and images in AstrBot temp.
        self.data_dir = StarTools.get_data_dir()
        self.artist_catalog = ArtistCatalogStore(self.data_dir)
        self.session_model_store = SessionModelStore(
            self.data_dir / "session_models.json"
        )
        self.session_model_store.recover_update(self.data_dir / "settings.json")
        migrate(self.data_dir, config)
        self.astrbot_temp_dir = Path(get_astrbot_temp_path())
        self.image_temp_dir = self.astrbot_temp_dir / "astrbot_plugin_image_generation"
        self.persisted_image_dir = self.data_dir / "generated_images"
        self.pending_task_refs_dir = self.data_dir / "pending_task_refs"
        self.page_upload_dir = ensure_image_dir(self.image_temp_dir / "page_uploads")

        # Initialize configuration management and per-session model bindings.
        self.codex_oauth_store = CodexOAuthStore(self.data_dir)
        self.config_manager = ConfigManager(
            config,
            settings_file=self.data_dir / "settings.json",
            oauth_store=self.codex_oauth_store,
        )
        for command in (
            self.generate_image_command,
            self.image_task_command,
            self.cancel_image_task_command,
            self.model_command,
            self.preset_command,
        ):
            command.image_filter.manager = self.config_manager
        self.generator_pool = ImageGeneratorPool(oauth_store=self.codex_oauth_store)

        # Initialize usage accounting.
        self.usage_manager = UsageManager(
            str(self.data_dir), self.config_manager.usage_settings
        )

        # Initialize image processing.
        self.image_processor = ImageProcessor(
            str(self.image_temp_dir),
            self.config_manager.usage_settings.max_image_size_mb,
            str(self.data_dir),
            allowed_local_base_dirs=[str(self.astrbot_temp_dir)],
        )
        self.image_processor.configure_generated_output(
            enabled=self.config_manager.generation.persist_generated_images,
            persist_dir=self.persisted_image_dir,
            limit=self.config_manager.generation.persisted_image_limit,
        )
        self.recent_context_image_cache = RecentContextImageCache()

        # Initialize task management.
        self.task_manager = TaskManager(
            generation_history_limit=self.config_manager.generation.generation_task_history_limit,
            generation_history_retention_days=self.config_manager.generation.generation_task_history_retention_days,
            enable_generation_task_history=self.config_manager.generation.enable_generation_task_history,
            max_queued_generation_tasks=self.config_manager.generation.max_queued_generation_tasks,
            persistence_file=self.data_dir / "generation_tasks.json",
        )

        # Initialize safety auditing.
        self.safety_auditor = SafetyAuditor(self.context, self.config_manager)

        # Initialize generation execution.
        self.generation_executor = GenerationExecutor(
            context=self.context,
            config_manager=self.config_manager,
            image_processor=self.image_processor,
            task_manager=self.task_manager,
            usage_manager=self.usage_manager,
            safety_auditor=self.safety_auditor,
            generator_pool=self.generator_pool,
            artist_catalog=self.artist_catalog,
        )

        self.router = SessionRouter(
            config_manager=self.config_manager,
            session_model_store=self.session_model_store,
            generator_pool=self.generator_pool,
        )
        self.commands = CommandHelpers(
            config_manager=self.config_manager, task_manager=self.task_manager
        )
        self.staging = ReferenceStaging(
            config_manager=self.config_manager,
            image_processor=self.image_processor,
            task_manager=self.task_manager,
            pending_task_refs_dir=self.pending_task_refs_dir,
        )
        self.completion = GenerationCompletion(
            staging=self.staging,
            task_manager=self.task_manager,
            generation_executor=self.generation_executor,
            generator_pool=self.generator_pool,
        )
        self.submission = GenerationService(
            safety_auditor=self.safety_auditor,
            config_manager=self.config_manager,
            router=self.router,
            staging=self.staging,
            task_manager=self.task_manager,
            generation_executor=self.generation_executor,
            usage_manager=self.usage_manager,
            completion=self.completion,
        )
        self.recovery = GenerationRecovery(
            config_manager=self.config_manager,
            router=self.router,
            staging=self.staging,
            task_manager=self.task_manager,
            generation_executor=self.generation_executor,
            completion=self.completion,
        )

        # Initialize the generator lazily after configuration is loaded.
        self.generator: ImageGenerator | None = None

        # Register WebUI Plugin Page APIs.
        self.page_api = ImageGenerationPageAPI(self)
        self.page_api.register()
        self._applied_settings = self.config_manager.export_full_config()

    # Lifecycle.

    async def initialize(self):
        """Run when the plugin is loaded."""
        if self.config_manager.adapter_config:
            self.generator = self.generator_pool.get_or_create(
                self.config_manager.adapter_config
            )
            self.generation_executor.refresh_request_semaphore()
            logger.info(
                f"{LOG} 初始化生图生成器: "
                f"供应商={safe_log_text(self.config_manager.adapter_config.name)}，"
                f"模型={safe_log_text(self.config_manager.adapter_config.model)}，"
                f"最大并发生图请求={self.config_manager.generation.max_concurrent_tasks}，"
                f"最大并发完整任务={self.config_manager.generation.max_running_generation_tasks}，"
                f"最大排队任务={self.config_manager.generation.max_queued_generation_tasks}"
            )
        else:
            logger.error(f"{LOG} 适配器配置加载失败，插件未初始化")

        resumable_records = self.task_manager.load_generation_history(
            self.usage_manager,
            resume_tasks_on_reload=self.config_manager.generation.resume_tasks_on_reload,
            resume_max_age_minutes=self.config_manager.generation.resume_task_max_age_minutes,
        )
        self.task_manager.create_task(
            self.generation_executor.retry_quota_settlements(),
            name="image_generation_quota_retry",
        )
        self.task_manager.configure_generation_queue(
            max_queued_generation_tasks=self.config_manager.generation.max_queued_generation_tasks
        )
        self.task_manager.start_generation_workers(
            self.config_manager.generation.max_running_generation_tasks
        )
        self.recovery.resume(resumable_records)
        self.staging.cleanup_orphans()

        # Register LLM tools.
        self._sync_llm_tools()
        self.context.service.provide(
            (ImageGenerationService, ImageGenerationServiceImpl(self))
        )

        logger.info(
            f"{LOG} 插件加载完成，模型: {safe_log_text(self.config_manager.adapter_config.model if self.config_manager.adapter_config else '未知')}"
        )

    async def terminate(self):
        """Run when the plugin is unloaded."""
        try:
            self.recent_context_image_cache.clear()
            await self.task_manager.cancel_all(
                preserve_active_tasks=self.config_manager.generation.resume_tasks_on_reload
            )
            await self.generator_pool.close_all()
            self.generator = None
            logger.info(f"{LOG} 插件已卸载")
        except Exception:
            logger.exception(f"{LOG} 卸载清理出错")

    # Internal helpers.

    def context_image_cache_key(self, event: AstrMessageEvent) -> str:
        """Return a sender-scoped cache key for one conversation."""
        sender_id = ""
        if hasattr(event, "get_sender_id"):
            sender_id = str(event.get_sender_id() or "").strip()
        req = event.get_extra("provider_request")
        cid = getattr(
            getattr(event, "agent_session", None), "session_id", None
        ) or getattr(getattr(req, "conversation", None), "cid", "")
        return f"{event.unified_msg_origin}\n{sender_id}\n{cid}"

    def get_recent_context_images(self, event: AstrMessageEvent) -> list[ImageData]:
        """Return recent validated images cached for one sender."""
        return self.recent_context_image_cache.get(self.context_image_cache_key(event))

    @filter.on_llm_request(priority=230000)
    async def cache_current_request_images(
        self,
        event: AstrMessageEvent,
        req: ProviderRequest,
    ) -> None:
        """Cache images attached directly to the current message.

        Read the event message chain because image-captioning plugins may clear
        ``req.image_urls`` before this hook runs. Replied images are excluded so
        a text reply cannot replace the sender's previously cached image.
        """
        references = self.image_processor.collect_direct_event_image_urls(event)
        if not references and req.image_urls:
            # Some runners replace message images with bare base64 before hooks.
            references = [
                reference.strip()
                for reference in req.image_urls
                if isinstance(reference, str) and reference.strip()
            ]
        if not references:
            return

        workspace_dir = self.image_processor.workspace_dir_for_origin(
            event.unified_msg_origin
        )
        images: list[ImageData] = []
        for reference in references:
            if image := await self.image_processor.download_image(
                reference,
                workspace_dir=workspace_dir,
                trusted_source=True,
            ):
                images.append(image)
        if not images:
            return

        self.recent_context_image_cache.put(
            self.context_image_cache_key(event),
            images,
        )
        logger.debug(
            f"{LOG} 已缓存当前发送者最近一条图片消息: "
            f"用户={mask_sensitive(self.context_image_cache_key(event))}，"
            f"图片={len(images)}张"
        )

    def _sync_llm_tools(self) -> None:
        """Synchronize enabled LLM tools with current configuration at runtime."""
        tool_specs: list[tuple[str, str, Any]] = [
            (LLM_TOOL_IMAGE_GENERATION, "generate_image", ImageGenerationTool),
            (LLM_TOOL_IMAGE_GENERATION, "list_image_models", ImageModelListTool),
            (LLM_TOOL_PRESET_QUERY, "query_image_presets", PresetQueryTool),
            (LLM_TOOL_TASK_MANAGEMENT, "manage_image_tasks", ImageTaskTool),
            (LLM_TOOL_PRESET_EDIT, "edit_image_presets", PresetEditTool),
        ]
        llm_tool_manager = None
        if hasattr(self.context, "get_llm_tool_manager"):
            llm_tool_manager = self.context.get_llm_tool_manager()

        tools_to_add = []
        for config_key, tool_name, tool_cls in tool_specs:
            enabled = self.config_manager.is_llm_tool_enabled(config_key)
            if tool_cls is ImageGenerationTool and enabled and not self.generator:
                logger.warning(f"{LOG} 生图工具已启用，但生成器未初始化")
                enabled = False
            if enabled:
                tool = tool_cls(plugin=self)
                if isinstance(tool, ImageGenerationTool):
                    tool.agent_delivery = (
                        self.config_manager.agent_delivery
                        and self.config_manager.is_llm_tool_enabled(
                            LLM_TOOL_TASK_MANAGEMENT
                        )
                    )
                    self._adjust_tool_parameters(tool)
                tools_to_add.append(tool)
            elif llm_tool_manager is not None and hasattr(
                llm_tool_manager, "remove_func"
            ):
                llm_tool_manager.remove_func(tool_name)

        if tools_to_add:
            self.context.add_llm_tools(*tools_to_add)
            logger.info(
                f"{LOG} 已注册 LLM 工具: "
                + ", ".join(tool.name for tool in tools_to_add)
            )

    def model_capabilities(self):
        """Use resolved model overrides for both the console and tool schemas."""
        for key, profile in self.config_manager.catalog.items():
            cfg = self.config_manager.resolve_adapter_config(
                key, fallback_to_default=False
            )
            if not cfg:
                continue
            try:
                caps = self.generator_pool.get_or_create(cfg).adapter.get_capabilities()
            except ValueError:
                continue
            if profile["references"] == "none":
                caps &= ~ImageCapability.IMAGE_TO_IMAGE
            if not profile["supports_ratio"]:
                caps &= ~ImageCapability.ASPECT_RATIO
            if not profile["supports_resolution"]:
                caps &= ~ImageCapability.RESOLUTION
            yield key, caps if profile["enabled"] else ImageCapability.NONE

    def _combined_provider_capabilities(self) -> ImageCapability:
        combined = ImageCapability.NONE
        for _, caps in self.model_capabilities():
            combined |= caps
        if (
            not self.config_manager.catalog
            and self.generator
            and self.generator.adapter
        ):
            return self.generator.adapter.get_capabilities()
        return combined

    def _adjust_tool_parameters(self, tool: ImageGenerationTool) -> None:
        """Adjust LLM tool parameters based on all configured provider capabilities."""
        capabilities = self._combined_provider_capabilities()
        task_tool_enabled = self.config_manager.is_llm_tool_enabled(
            LLM_TOOL_TASK_MANAGEMENT
        )
        if capabilities != ImageCapability.NONE:
            adjust_tool_parameters(
                tool,
                capabilities,
                task_tool_enabled=task_tool_enabled,
            )
        elif not task_tool_enabled:
            props = tool.parameters.get("properties", {})
            props.pop("task_references", None)
            props.pop("delivery_mode", None)
        props = tool.parameters.get("properties", {})
        if not self.config_manager.personas:
            props.pop("persona", None)
            return
        persona_props = props.get("persona")
        if not isinstance(persona_props, dict):
            return
        persona_props.pop("enum", None)
        if persona_names := "、".join(self.config_manager.personas):
            persona_props["description"] = (
                str(persona_props.get("description", "")).rstrip("。")
                + f"。可用人设: {persona_names}"
            )

    def create_background_task(
        self, coro: Coroutine[Any, Any, Any], name: str | None = None
    ) -> asyncio.Task:
        """Create a background task and register it with the task manager."""
        return self.task_manager.create_task(coro, name=name)

    def apply_config_update(self) -> None:
        """Reconfigure only affected subsystems, preserving active jobs and permits."""
        cfg = self.config_manager
        current = cfg.export_full_config()
        changed = {k for k, v in current.items() if v != self._applied_settings.get(k)}
        # Record the attempted state before applying so a rollback reconfigures
        # every affected subsystem, including one that failed partway through.
        self._applied_settings = current
        if "user_limits" in changed:
            self.usage_manager.update_settings(cfg.usage_settings)
            self.image_processor.update_settings(cfg.usage_settings.max_image_size_mb)
        if "generation_runtime" in changed:
            self.generation_executor.refresh_request_semaphore()
            self.task_manager.configure_generation_queue(
                max_queued_generation_tasks=cfg.generation.max_queued_generation_tasks
            )
            self.task_manager.update_generation_worker_count(
                cfg.generation.max_running_generation_tasks
            )
        providers = changed & {
            "providers",
            "generation_runtime",
            "generation",
            "routing",
            "retry",
            "failover",
            "models",
        }
        if providers:
            self.generator_pool.invalidate_changed(cfg)
            self.generator = (
                self.generator_pool.get_or_create(cfg.adapter_config)
                if cfg.adapter_config
                else None
            )
        if providers or changed & {"enable_llm_tool", "prompt_templates"}:
            self._sync_llm_tools()
        # Apply retention changes last because pruning cannot be undone.
        if "history" in changed:
            self.image_processor.configure_generated_output(
                enabled=cfg.generation.persist_generated_images,
                persist_dir=self.persisted_image_dir,
                limit=cfg.generation.persisted_image_limit,
            )
            self.task_manager.configure_generation_history(
                generation_history_limit=cfg.generation.generation_task_history_limit,
                generation_history_retention_days=cfg.generation.generation_task_history_retention_days,
                enable_generation_task_history=cfg.generation.enable_generation_task_history,
                resume_tasks_on_reload=cfg.generation.resume_tasks_on_reload,
            )

    async def close_retired_generators(self):
        try:
            if self.completion.retired_generators_idle():
                await self.generator_pool.close_retired()
        except Exception:
            logger.exception(f"{LOG} 清理已停用的生成器失败")

    async def switch_generation_model(self, model: str) -> None:
        """Persist and activate the global default generation model.

        Args:
            model: Full model identifier in `provider/model` form.
        """
        from .core.config.changes import save_changes

        routing = self.config_manager.export_full_config()["routing"]
        save_changes(
            self.config_manager,
            self.session_model_store,
            {"routing": routing},
            {"routing": {**routing, "default_model": model}},
            apply=self.apply_config_update,
        )
        await self.close_retired_generators()

    # Stop propagation after yielding replies so AstrBot can finish the handler trace.

    @image_command("生图任务")
    async def image_task_command(self, event: AstrMessageEvent, task_id: str = ""):
        """Show image generation tasks or one task detail."""
        async for result in tasks.image_task_command(self, event, task_id):
            yield result
        event.stop_event()

    @image_command("生图取消")
    async def cancel_image_task_command(
        self, event: AstrMessageEvent, task_id: str = ""
    ):
        """Cancel one image generation task."""
        async for result in tasks.cancel_image_task_command(self, event, task_id):
            yield result
        event.stop_event()

    @image_command("生图")
    async def generate_image_command(self, event: AstrMessageEvent):
        """Handle the image generation command."""
        async for result in generate.generate_image_command(self, event):
            yield result
        event.stop_event()

    @image_command("生图模型")
    async def model_command(self, event: AstrMessageEvent):
        """View or switch the image generation model for current session or globally."""
        async for result in models.model_command(self, event):
            yield result
        event.stop_event()

    @image_command("预设")
    async def preset_command(self, event: AstrMessageEvent):
        """Manage image generation presets."""
        async for result in presets.preset_command(self, event):
            yield result
        event.stop_event()
