from __future__ import annotations

import asyncio
import time
from dataclasses import replace

from astrbot.api import logger
from astrbot.api.star import Context

from ..adapters.generator import ImageGenerator, ImageGeneratorPool
from ..adapters.registry import REGISTRY
from ..adapters.runtime import AttemptRuntime
from ..adapters.scheduling import Dispatch, Group, RequestLimit
from ..audit.safety import SafetyAuditor
from ..config.manager import ConfigManager
from ..delivery.sender import ResultSender
from ..formatting.result import (
    build_result_info_message,
)
from ..routing.catalog import switch_reason
from ..routing.policy import failover
from ..routing.requirements import RequestRequirements
from ..shared.constants import UNSPECIFIED_OPTION
from ..shared.logging import log_prefix, safe_log_error_body, safe_log_text
from ..shared.nai_artist_store import ArtistCatalogStore
from ..shared.types import (
    AdapterRequest,
    AdapterType,
    GenerationResult,
    ImageCapability,
    ImageData,
)
from ..tasks.manager import TaskManager
from ..tasks.models import GenerationAttempt, GenerationTask, GenerationTaskItemStatus
from ..tasks.usage import UsageManager
from .image_processor import ImageProcessor
from .image_utils import validate_aspect_ratio, validate_resolution

LOG = log_prefix("GenerationExecutor")


def output_sizes(images):
    """Read actual output dimensions without decoding or re-encoding pixels."""
    from io import BytesIO

    from PIL import Image

    sizes = []
    for data in images:
        try:
            with Image.open(BytesIO(data)) as image:
                sizes.append(f"{image.width}x{image.height}")
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
    return sizes


class GenerationExecutor:
    """Execute image generation tasks and delivery side effects."""

    def __init__(
        self,
        *,
        context: Context,
        config_manager: ConfigManager,
        image_processor: ImageProcessor,
        task_manager: TaskManager,
        usage_manager: UsageManager,
        safety_auditor: SafetyAuditor,
        generator_pool: ImageGeneratorPool | None = None,
        artist_catalog: ArtistCatalogStore | None = None,
    ):
        """Initialize the generation executor.

        Args:
            context: AstrBot runtime context used to send messages.
            config_manager: Runtime plugin configuration manager.
            image_processor: Image persistence and validation helper.
            task_manager: Generation task state manager.
            usage_manager: Usage accounting manager.
            safety_auditor: Prompt and generated image auditor.
            generator_pool: Optional pooled generator registry used for
                cross-channel retry and fallback model failover.
            artist_catalog: Optional persistent NovelAI artist catalog.
        """
        self.sender = ResultSender(context, config_manager, task_manager.receipts)
        self.config_manager = config_manager
        self.image_processor = image_processor
        self.task_manager = task_manager
        self.usage_manager = usage_manager
        self.safety_auditor = safety_auditor
        self.generator_pool = generator_pool
        self.artist_catalog = artist_catalog
        self.groups: dict[str, Group] = {}
        self.request_semaphore = RequestLimit(
            self.config_manager.generation.max_concurrent_tasks
        )

    def refresh_request_semaphore(self) -> None:
        """Refresh request-level concurrency limit from current configuration."""
        self.request_semaphore.resize(
            self.config_manager.generation.max_concurrent_tasks
        )

    def bind(
        self, record: GenerationTask, generator: ImageGenerator, images: list[ImageData]
    ):
        """Resolve the complete route before enqueue, including recovered jobs."""
        from functools import partial

        record.runtime.fallback_channels = self._fallback_channels(record.model, record)
        return partial(self.execute, record, generator, images)

    def _fallback_channels(self, key, record):
        if not self.generator_pool or not key:
            return ()
        return tuple(
            (
                candidate,
                reason,
                self.generator_pool.get_or_create(config),
                self.config_manager.catalog.get(candidate, {}),
            )
            for candidate, reason, config in failover(self.config_manager, key, record)
        )

    async def execute(
        self,
        record: GenerationTask,
        generator: ImageGenerator,
        images: list[ImageData],
    ) -> None:
        """Run admitted or recovered work from the same task record."""
        try:
            await self._execute(record, generator, images)
        except Exception:
            self.settle_generation_task_quota_once(record.task_id)
            raise

    async def _execute(
        self,
        record: GenerationTask,
        active_generator: ImageGenerator,
        images: list[ImageData],
    ) -> None:
        task_id = record.task_id
        aspect_ratio = record.aspect_ratio
        resolution = record.resolution
        capabilities = active_generator.adapter.get_capabilities()
        task_log = log_prefix("Task", task_id)
        logger.debug(
            f"{task_log} 请求尺寸: 宽高比={safe_log_text(aspect_ratio)}，"
            f"分辨率={safe_log_text(resolution)}"
        )
        if not (capabilities & ImageCapability.IMAGE_TO_IMAGE) and images:
            self.task_manager.mark_generation_task_failed(
                task_id,
                "当前适配器不支持参考图，已取消任务",
                error_code="invalid_reference_image",
                retryable=False,
                billing_status="none",
            )
            return

        if (
            not (capabilities & ImageCapability.ASPECT_RATIO)
            and aspect_ratio != UNSPECIFIED_OPTION
        ):
            logger.debug(
                f"{task_log} 当前适配器不支持指定比例，已忽略参数: {safe_log_text(aspect_ratio)}"
            )
            aspect_ratio = UNSPECIFIED_OPTION

        if (
            not (capabilities & ImageCapability.RESOLUTION)
            and resolution != UNSPECIFIED_OPTION
        ):
            logger.debug(
                f"{task_log} 当前适配器不支持指定分辨率，已忽略参数: {safe_log_text(resolution)}"
            )
            resolution = UNSPECIFIED_OPTION

        final_ar = validate_aspect_ratio(aspect_ratio) or None
        if final_ar == UNSPECIFIED_OPTION:
            final_ar = None
        final_res = validate_resolution(resolution)
        if final_res == UNSPECIFIED_OPTION:
            final_res = None

        self.task_manager.update_generation_task_references(
            task_id,
            reference_image_count=len(images),
        )

        logger.debug(
            f"{task_log} 生图请求已规范化: 数量={record.requested_count}张，参考图={len(images)}张，"
            f"宽高比={safe_log_text(final_ar or UNSPECIFIED_OPTION)}，"
            f"分辨率={safe_log_text(final_res or UNSPECIFIED_OPTION)}"
        )

        await self._do_generate_and_send(
            record, active_generator, images, final_ar, final_res
        )

    def settle_generation_task_quota_once(
        self, task_id: str, *, actual_count: int | None = None
    ) -> None:
        """Persist usage and its receipt before marking task history settled."""
        record = self.task_manager.get_generation_task(task_id)
        if (
            not record
            or record.quota_state_unknown
            or record.quota_settled
            or record.quota_released
        ):
            return
        if actual_count is None:
            if not record.usage_scope:
                return
            actual_count = record.result_count or len(record.result_paths)
        if not self.usage_manager.settle_task(record, actual_count=actual_count):
            return
        record.quota_usage_summary = self.usage_manager.format_usage(record)
        self.task_manager.mark_generation_task_quota_settled(task_id)

    async def retry_quota_settlements(self) -> None:
        """Retry quota writes independently of task completion callbacks."""
        while True:
            await asyncio.sleep(2)
            for task_id, actual_count in self.usage_manager.pending_settlements():
                self.settle_generation_task_quota_once(
                    task_id, actual_count=actual_count
                )

    async def _do_generate_and_send(
        self,
        record: GenerationTask,
        active_generator: ImageGenerator,
        images: list[ImageData],
        aspect_ratio: str | None,
        resolution: str | None,
    ) -> None:
        task_id = record.task_id
        image_count = record.requested_count
        unified_msg_origin = record.unified_msg_origin
        start_time = time.time()
        task_log = log_prefix("Task", task_id)
        skip_direct_delivery = not record.auto_send or not unified_msg_origin
        logger.debug(
            f"{task_log} 调用生图适配器: 数量={image_count}张，参考图={len(images)}张，"
            f"宽高比={safe_log_text(aspect_ratio or UNSPECIFIED_OPTION)}，"
            f"分辨率={safe_log_text(resolution or UNSPECIFIED_OPTION)}"
        )

        preserved_paths = list(record.pending_paths)
        preserved_count = max(0, record.result_count)
        remaining_count = max(0, image_count - preserved_count)

        used_models: list[str] = []
        if remaining_count > 0:
            if not await self._prepare_novelai_prompt(record, active_generator, images):
                return
            converted_images = await active_generator.convert_reference_images(images)
            (
                new_file_paths,
                new_count,
                errors,
                used_models,
            ) = await self._generate_image_requests_concurrently(
                record=record,
                task_log=task_log,
                images=converted_images,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
                generator=active_generator,
                start_index=preserved_count + 1,
                initial_generated_count=preserved_count,
            )
            generated_file_paths = [*preserved_paths, *new_file_paths]
            generated_count = preserved_count + new_count
        else:
            generated_file_paths = preserved_paths
            generated_count = preserved_count
            errors = []

        duration = time.time() - start_time

        if not generated_file_paths:
            error = "; ".join(errors) or "模型未返回图片"
            error_code, retryable, billing_status = self._summarize_failure_meta(record)
            self.task_manager.mark_generation_task_failed(
                task_id,
                error,
                error_code=error_code,
                retryable=retryable,
                billing_status=billing_status,
            )
            return

        logger.debug(
            f"{task_log} 生成请求汇总: 耗时={duration:.2f}秒，"
            f"结果={generated_count}/{image_count}张，失败={len(errors)}项"
        )

        image_allowed, image_reason = await self.safety_auditor.audit_generated_images(
            prompt=record.optimized_prompt or record.prompt,
            image_paths=generated_file_paths,
            unified_msg_origin=unified_msg_origin,
        )
        if not image_allowed:
            self.settle_generation_task_quota_once(
                task_id,
                actual_count=generated_count,
            )
            self.task_manager.mark_generation_task_failed(
                task_id,
                f"图片内容审核未通过: {image_reason}",
                error_code="image_safety_blocked",
                retryable=False,
                billing_status="unknown",
            )
            return

        result_message = "图片已生成"
        if errors:
            result_message = f"{result_message}；部分失败: {'; '.join(errors)}"

        self.settle_generation_task_quota_once(
            task_id,
            actual_count=generated_count,
        )

        model_label = ""
        if used_models:
            model_label = ", ".join(used_models)
        elif active_generator.adapter_config:
            cfg = active_generator.adapter_config
            model_label = f"{cfg.name}/{cfg.model}" if cfg.name else cfg.model

        if model_label:
            record.used_models = list(used_models) or [model_label]

        if skip_direct_delivery:
            self.task_manager.mark_generation_task_succeeded(
                task_id,
                result_count=generated_count,
                result_paths=generated_file_paths,
                message=result_message,
            )
            return

        info_message = build_result_info_message(
            self.config_manager,
            self.usage_manager,
            unified_msg_origin=unified_msg_origin,
            is_usage_limit_admin=record.is_usage_limit_admin,
            duration=duration,
            result_count=generated_count,
            task_id=task_id,
            quota_record=record,
            model=model_label,
        )

        record.runtime.approved = tuple(generated_file_paths)
        delivery = await self.sender.send_batches(
            record,
            generated_file_paths,
            info_message=info_message,
        )
        if delivery.errors:
            delivery_message = (
                f"图片已生成；已发送 {delivery.sent_batches} 批，"
                f"发送失败 {len(delivery.errors)} 批: {'; '.join(delivery.errors)}"
            )
        else:
            delivery_message = "图片已发送"
        if errors:
            delivery_message = f"{delivery_message}；部分生成失败: {'; '.join(errors)}"

        self.task_manager.mark_generation_task_succeeded(
            task_id,
            result_count=generated_count,
            result_paths=generated_file_paths,
            message=delivery_message,
        )

    async def _prepare_novelai_prompt(self, record, generator, images) -> bool:
        """Optimize once per NAI task, after routing, before any paid image POST.

        The optional text endpoint receives no image bytes or generation key.
        Keep existing admission and generated-image audit behavior unchanged.
        An enabled optimizer never silently falls back to a raw image request.
        """
        cfg = generator.adapter_config
        if not cfg or cfg.type != AdapterType.NOVELAI:
            return True
        if cfg.extra.get("prompt_optimizer_enabled") is not True:
            return True

        from ..shared.nai_artist_pool import recent_artists
        from .novelai_optimization import optimize_novelai_task

        async def fail(message):
            record.prompt_optimization_status = "failed"
            self.settle_generation_task_quota_once(record.task_id)
            self.task_manager.mark_generation_task_failed(
                record.task_id,
                message,
                error_code="prompt_optimization_failed",
                retryable=False,
                billing_status="none",
            )
            return False

        if record.prompt_optimization_status == "optimized":
            return bool(record.optimized_prompt) or await fail(
                "优化结果缺失，请重新提交任务"
            )
        if record.prompt_optimization_status:
            return await fail("此前优化状态不确定；为防重复计费，请重新提交任务")
        if record.primary is None:
            return await fail("缺少已解析的主渠道参数，请重新提交任务")
        if not cfg.api_keys:
            return await fail("未配置 NovelAI 生图 API Key")
        record.prompt_optimization_status = "optimizing"
        try:
            self.task_manager.checkpoint_remote(record)
            store = getattr(self, "artist_catalog", None)
            optimized = await optimize_novelai_task(
                record,
                generator,
                images,
                recent=recent_artists(self.task_manager, record),
                artist_catalog=store.snapshot() if store is not None else None,
            )
        except Exception:  # noqa: BLE001
            return await fail("NovelAI 提示词优化失败，未发出付费生图请求")
        if optimized.error:
            return await fail(optimized.error)
        # Reuse the existing configured prompt auditor for an actually changed
        # prompt. Disabled AI audits stay disabled; no new audit setting.
        optimized_input = optimized.positive + (
            "\n负面提示词：" + optimized.negative if optimized.negative else ""
        )
        original_input = record.prompt + (
            "\n负面提示词：" + record.primary.negative_prompt
            if record.primary.negative_prompt
            else ""
        )
        if optimized_input != original_input:
            allowed, _ = await self.safety_auditor.audit_prompt(
                optimized_input, record.unified_msg_origin
            )
            if not allowed:
                return await fail("优化后的提示词未通过现有内容审核")
        record.optimized_prompt = optimized.positive
        record.primary = replace(record.primary, negative_prompt=optimized.negative)
        record.prompt_optimization_status = "optimized"
        try:
            self.task_manager.checkpoint_remote(record)
        except OSError:
            return await fail("优化结果无法保存，未发出付费生图请求")
        return True

    async def _generate_image_requests_concurrently(
        self,
        *,
        record: GenerationTask,
        task_log: str,
        images: list[ImageData],
        aspect_ratio: str | None,
        resolution: str | None,
        generator: ImageGenerator,
        start_index: int = 1,
        initial_generated_count: int = 0,
    ) -> tuple[list[str], int, list[str], list[str]]:
        """Generate all requested images concurrently under request-level limits."""
        task_id = record.task_id
        image_count = record.requested_count
        generated_file_paths: list[str] = []
        generated_count = 0
        total_generated_count = max(0, initial_generated_count)
        errors: list[str] = []
        used_models: list[str] = []
        pending_tasks: dict[asyncio.Task, int] = {}
        next_index = max(1, start_index)
        remaining_requests = max(0, image_count - next_index + 1)
        max_pending_requests = min(
            remaining_requests,
            max(1, self.config_manager.generation.max_concurrent_tasks),
        )

        async def schedule_next_request() -> None:
            nonlocal next_index
            if next_index > image_count:
                return
            current_index = next_index
            next_index += 1
            self.task_manager.update_generation_task_item_result(
                task_id,
                index=current_index,
                status="running",
            )
            self.task_manager.update_generation_task_progress(
                task_id,
                current_index=current_index,
                result_count=total_generated_count,
                message=(
                    f"子请求 {current_index}/{image_count} 已调度，"
                    f"结果图片 {total_generated_count} 张"
                ),
            )
            task = asyncio.create_task(
                self._generate_one_image_request(
                    AdapterRequest(
                        prompt=record.optimized_prompt or record.prompt,
                        images=images,
                        aspect_ratio=aspect_ratio,
                        resolution=resolution,
                        task_id=task_id,
                        batch_index=current_index,
                        batch_count=image_count,
                        negative_prompt=record.negative_prompt,
                        parameters=record.parameters,
                        gif_requested=record.gif_requested,
                    ),
                    generator=generator,
                ),
                name=f"image_generation_request:{task_id}:{current_index}",
            )
            pending_tasks[task] = current_index

        while len(pending_tasks) < max_pending_requests:
            await schedule_next_request()

        try:
            while pending_tasks:
                done_tasks, _ = await asyncio.wait(
                    pending_tasks,
                    return_when=asyncio.FIRST_COMPLETED,
                )

                for done_task in done_tasks:
                    current_index = pending_tasks.pop(done_task)
                    used_model = ""
                    # exception() preserves cancellation and exposes provider failures
                    # without logging raw response bodies or tracebacks.
                    exc = done_task.exception()
                    if exc is not None:
                        error_message = (
                            f"第 {current_index} 张生成失败: "
                            f"{safe_log_error_body(exc, 200)}"
                        )
                        errors.append(error_message)
                        self.task_manager.update_generation_task_item_result(
                            task_id,
                            index=current_index,
                            status="failed",
                            error=str(exc),
                            error_code="execution_error",
                            retryable=False,
                        )
                        logger.debug(
                            f"{task_log} {safe_log_error_body(error_message, 200)}"
                        )

                        continue

                    outcome = done_task.result()
                    if isinstance(outcome, tuple):
                        result, used_model = outcome
                    else:
                        result = outcome
                    if result is None:
                        continue

                    if result.error and not result.images:
                        error_message = f"第 {current_index} 张生成失败: {result.error}"
                        errors.append(error_message)
                        self.task_manager.update_generation_task_item_result(
                            task_id,
                            index=current_index,
                            status="failed",
                            error=result.error,
                            error_code=result.error_code or "provider_error",
                            retryable=result.retryable,
                        )
                        log_failed_item = (
                            logger.warning if image_count > 1 else logger.debug
                        )
                        log_failed_item(
                            f"{task_log} {safe_log_error_body(error_message, 200)}"
                        )
                    elif not result.images:
                        error_message = f"第 {current_index} 张生成失败: 模型未返回图片"
                        errors.append(error_message)
                        self.task_manager.update_generation_task_item_result(
                            task_id,
                            index=current_index,
                            status="failed",
                            error="模型未返回图片",
                            error_code=result.error_code or "invalid_response",
                            retryable=result.retryable,
                        )
                        log_failed_item = (
                            logger.warning if image_count > 1 else logger.debug
                        )
                        log_failed_item(f"{task_log} {error_message}")
                    else:
                        if result.error:
                            errors.append(
                                f"第 {current_index} 次请求部分成功: {result.error}"
                            )
                        saved_count = 0
                        for img_bytes in result.images:
                            # Adapters can return more than one image per request.
                            # Never save/charge more images than were admitted.
                            if total_generated_count >= image_count:
                                self.task_manager.update_generation_task_item_result(
                                    task_id,
                                    index=current_index,
                                    status="succeeded",
                                    result_count=saved_count,
                                )
                                break
                            file_path = self.image_processor.save_generated_image(
                                task_id, img_bytes
                            )
                            if file_path:
                                generated_file_paths.append(file_path)
                                generated_count += 1
                                total_generated_count += 1
                                saved_count += 1
                                self.task_manager.record_generation_task_output(
                                    task_id, file_path
                                )
                            else:
                                error_message = (
                                    f"第 {current_index} 张生成失败: 未能保存图片"
                                )
                                errors.append(error_message)
                                self.task_manager.update_generation_task_item_result(
                                    task_id,
                                    index=current_index,
                                    status="failed",
                                    result_count=saved_count,
                                    error="未能保存图片",
                                    error_code="storage_error",
                                    retryable=False,
                                )
                                log_failed_item = (
                                    logger.warning if image_count > 1 else logger.debug
                                )
                                log_failed_item(f"{task_log} {error_message}")
                                break
                        else:
                            self.task_manager.update_generation_task_item_result(
                                task_id,
                                index=current_index,
                                status="succeeded",
                                result_count=saved_count,
                            )
                        if saved_count:
                            if used_model and used_model not in used_models:
                                used_models.append(used_model)
                            for image in result.auxiliary_images:
                                if path := self.image_processor.save_generated_image(
                                    task_id, image
                                ):
                                    generated_file_paths.append(path)
                                    self.task_manager.record_generation_task_output(
                                        task_id, path, counted=False
                                    )

                    self.task_manager.update_generation_task_progress(
                        task_id,
                        current_index=min(next_index, image_count),
                        result_count=total_generated_count,
                        message=(
                            f"子请求 {min(next_index - 1, image_count)}/{image_count} 已完成，"
                            f"结果图片 {total_generated_count} 张"
                        ),
                    )

                    if next_index <= image_count:
                        await schedule_next_request()
        except asyncio.CancelledError:
            if not self.task_manager.is_preserving_active_tasks_for_reload():
                self.task_manager.mark_unfinished_generation_task_items_cancelled(
                    task_id,
                    reason="任务已取消",
                )
            raise
        finally:
            for pending_task in pending_tasks:
                pending_task.cancel()
            if pending_tasks:
                await asyncio.gather(*pending_tasks, return_exceptions=True)

        return generated_file_paths, generated_count, errors, used_models

    async def _run_generator_request(
        self,
        active_generator: ImageGenerator,
        request: AdapterRequest,
    ) -> GenerationResult:
        """Provider waits precede the global HTTP permit."""
        cfg = active_generator.adapter_config
        runtime = AttemptRuntime()
        if request.task_id:
            runtime.retry_status_callback = lambda retry, maximum: (
                self.task_manager.update_generation_task_retry_status(
                    request.task_id,
                    current_index=request.batch_index,
                    retry_attempt=retry,
                    max_retry_attempts=maximum,
                )
            )
        record = None
        if cfg:
            group = self.groups.setdefault("provider:" + cfg.name, Group())
            if request.task_id:
                record = self.task_manager.get_generation_task(request.task_id)
                if (
                    record
                    and record.primary
                    and record.model == ImageGeneratorPool.model_key(cfg)
                ):
                    request = replace(
                        request,
                        native_size=record.primary.native_size,
                        negative_prompt=record.primary.negative_prompt,
                        parameters=record.primary.parameters,
                    )
            if REGISTRY[cfg.type].resumable_poll and request.task_id and record:
                runtime.remote = record.remote_jobs.setdefault(
                    str(request.batch_index), {}
                )
                runtime.checkpoint = lambda: self.task_manager.checkpoint_remote(record)
                runtime.preserving = (
                    self.task_manager.is_preserving_active_tasks_for_reload
                )
            runtime.dispatch = Dispatch(group, cfg.schedule, self.request_semaphore)
        attempt = None
        if cfg and request.task_id and record and request.batch_index in record.items:
            attempt = GenerationAttempt(
                ImageGeneratorPool.model_key(cfg),
                request.native_size or "",
                negative_prompt=request.negative_prompt,
                parameters=request.parameters,
            )
            record.items[request.batch_index].attempts.append(attempt)
            # Persist before dispatch so a process crash cannot silently replay a POST.
            self.task_manager.checkpoint_remote(record)
        try:
            result = await active_generator.generate_preconverted(
                request, images=request.images, runtime=runtime
            )
        except asyncio.CancelledError:
            if attempt:
                attempt.state = "unknown"
            raise
        except Exception:
            if attempt:
                attempt.state = "failed"
            raise
        if attempt:
            if result and result.images:
                attempt.output_sizes = output_sizes(result.images)
            attempt.state = (
                "succeeded"
                if result and result.images
                else (
                    "unknown"
                    if result and result.error_code == "submission_unknown"
                    else "failed"
                )
            )
        return result

    async def _generate_one_image_request(
        self,
        request: AdapterRequest,
        *,
        generator: ImageGenerator,
    ) -> tuple[GenerationResult | None, str]:
        """Run one adapter generation request with optional cross-channel/fallback retry."""
        active_generator = generator
        primary_key = (
            ImageGeneratorPool.model_key(active_generator.adapter_config)
            if active_generator.adapter_config
            else ""
        )
        primary_result = await self._run_generator_request(active_generator, request)
        if primary_result and primary_result.stop_failover:
            return primary_result, primary_key
        if primary_result and primary_result.images:
            return primary_result, primary_key

        record = (
            self.task_manager.get_generation_task(request.task_id)
            if request.task_id
            else None
        )
        if (
            (record and record.model_locked)
            or not self.generator_pool
            or not primary_key
        ):
            return primary_result, primary_key

        candidates = record.runtime.fallback_channels if record else None
        if candidates is None:
            candidates = self._fallback_channels(primary_key, record)
        if not candidates:
            return primary_result, primary_key

        task_log = log_prefix("Task", request.task_id)
        primary_error = (
            primary_result.error
            if primary_result and primary_result.error
            else "模型未返回图片"
        )
        attempt_errors = [f"{primary_key}: {primary_error}"]

        requirements = (
            RequestRequirements.from_task(record)
            if record
            else RequestRequirements(
                references=len(request.images),
                gif=request.gif_requested,
                ratio=request.aspect_ratio,
                resolution=request.resolution,
                negative_prompt=request.negative_prompt,
                parameters=request.parameters,
            )
        )
        from ..routing.policy import allows_fallback

        settings = self.config_manager.model_routing_settings
        previous_result = primary_result
        source_policy = self.config_manager.catalog.get(primary_key, {}).get(
            "policy", {}
        )
        attempted_groups = []
        for cand_key, reason, cand_gen, profile in candidates:
            group = profile.get("logical_id", cand_key).casefold()
            reason = switch_reason(reason, group, attempted_groups, settings)
            if not source_policy.get(reason, True) or not profile.get("policy", {}).get(
                "target", True
            ):
                continue
            if not reason or not allows_fallback(
                previous_result, settings, len(attempt_errors), reason
            ):
                continue
            if not profile:
                continue
            try:
                resolved = requirements.resolve(profile)
            except ValueError:
                continue
            cand_cfg = cand_gen.adapter_config
            if not cand_gen.adapter:
                continue
            if (
                getattr(cand_gen.adapter, "requires_api_key", True)
                and not cand_cfg.api_keys
            ):
                logger.debug(
                    f"{task_log} 跳过未配置 API Key 的候选模型: {safe_log_text(cand_key)}"
                )
                continue
            cand_caps = cand_gen.adapter.get_capabilities()
            if request.images and not (cand_caps & ImageCapability.IMAGE_TO_IMAGE):
                logger.debug(
                    f"{task_log} 跳过不支持图生图的候选模型: {safe_log_text(cand_key)}"
                )
                continue

            reason_label = (
                "同模型跨渠道重试" if reason == "cross_channel" else "回退模型"
            )
            logger.warning(
                f"{task_log} 模型 {safe_log_text(primary_key)} 生成失败，"
                f"尝试{reason_label} -> {safe_log_text(cand_key)}"
            )
            if request.task_id:
                existing_record = self.task_manager.get_generation_task(request.task_id)
                self.task_manager.update_generation_task_progress(
                    request.task_id,
                    current_index=request.batch_index,
                    result_count=existing_record.result_count if existing_record else 0,
                    message=f"主模型失败，正在尝试{reason_label}: {cand_key}",
                )

            cand_request = replace(
                request,
                negative_prompt=resolved.negative_prompt,
                parameters=resolved.parameters,
                native_size=resolved.native_size,
                aspect_ratio=(
                    requirements.ratio
                    if (cand_caps & ImageCapability.ASPECT_RATIO)
                    else None
                ),
                resolution=(
                    requirements.resolution
                    if (cand_caps & ImageCapability.RESOLUTION)
                    else None
                ),
            )
            attempted_groups.append(group)
            cand_result = await self._run_generator_request(cand_gen, cand_request)
            previous_result = cand_result
            source_policy = profile["policy"]
            if cand_result and cand_result.stop_failover:
                return cand_result, cand_key
            if cand_result and cand_result.images:
                logger.info(f"{task_log} {reason_label}成功: {safe_log_text(cand_key)}")
                return cand_result, cand_key

            cand_err = (
                cand_result.error
                if cand_result and cand_result.error
                else "模型未返回图片"
            )
            attempt_errors.append(f"{cand_key}: {cand_err}")

        return (
            GenerationResult(
                images=None,
                error="；".join(attempt_errors),
                error_code=(
                    previous_result.error_code
                    if previous_result and previous_result.error_code
                    else (primary_result.error_code if primary_result else "")
                ),
                retryable=(
                    previous_result.retryable
                    if previous_result and previous_result.retryable is not None
                    else (primary_result.retryable if primary_result else None)
                ),
            ),
            primary_key,
        )

    @staticmethod
    def _summarize_failure_meta(
        record: GenerationTask,
    ) -> tuple[str, bool | None, str]:
        """Summarize failure error_code, retryable, and billing_status from items."""
        failed = [
            item
            for item in record.items.values()
            if item.status == GenerationTaskItemStatus.FAILED
        ]
        codes = {item.error_code for item in failed}
        error_code = (
            next(iter(codes))
            if len(codes) == 1 and "" not in codes
            else "generation_failed"
        )
        retryable = None
        if any(item.retryable is False for item in failed):
            retryable = False
        elif failed and all(item.retryable is True for item in failed):
            retryable = True
        no_upstream_billing_codes = {
            "validation",
            "invalid_reference_image",
            "authentication",
            "connect",
        }
        billing_status = (
            "none" if codes and codes <= no_upstream_billing_codes else "unknown"
        )
        return error_code, retryable, billing_status
