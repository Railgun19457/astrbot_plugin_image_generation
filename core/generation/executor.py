from __future__ import annotations

import asyncio
import time

from astrbot.api import logger
from astrbot.api.event import MessageChain
from astrbot.api.star import Context

from ..adapters.generator import ImageGenerator, ImageGeneratorPool
from ..adapters.scheduling import Dispatch, Group
from ..audit.safety import SafetyAuditor
from ..config.manager import ConfigManager
from ..formatting.result import (
    build_result_info_message,
    format_generation_failure_message,
)
from ..references.collector import ensure_image_data
from ..shared.constants import UNSPECIFIED_OPTION
from ..shared.logging import log_prefix, safe_log_error_body, safe_log_text
from ..shared.types import (
    GenerationRequest,
    GenerationResult,
    ImageCapability,
    ImageData,
)
from ..tasks.ids import new_task_id
from ..tasks.manager import TaskManager
from ..tasks.models import GenerationAttempt
from ..tasks.usage import UsageManager
from .image_processor import ImageProcessor
from .image_utils import validate_aspect_ratio, validate_resolution

LOG = log_prefix("GenerationExecutor")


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
        """
        self.context = context
        self.config_manager = config_manager
        self.image_processor = image_processor
        self.task_manager = task_manager
        self.usage_manager = usage_manager
        self.safety_auditor = safety_auditor
        self.generator_pool = generator_pool
        self.generator: ImageGenerator | None = None
        self.groups: dict[str, Group] = {}
        self.request_semaphore: asyncio.Semaphore | None = None

    def update_generator(self, generator: ImageGenerator | None) -> None:
        """Update the active image generator.

        Args:
            generator: Current generator instance, or ``None`` when unavailable.
        """
        self.generator = generator

    def refresh_request_semaphore(self) -> None:
        """Refresh request-level concurrency limit from current configuration."""
        self.request_semaphore = asyncio.Semaphore(
            self.config_manager.max_concurrent_tasks
        )

    async def generate_and_send_image_async(
        self,
        prompt: str,
        unified_msg_origin: str,
        images_data: list[ImageData | tuple[bytes, str]] | None = None,
        aspect_ratio: str = "1:1",
        resolution: str = "1K",
        image_count: int = 1,
        task_id: str | None = None,
        is_usage_limit_admin: bool = False,
        auto_send: bool = True,
        gif_requested: bool = False,
        generator: ImageGenerator | None = None,
        existing_result_paths: list[str] | None = None,
        existing_result_count: int = 0,
    ) -> None:
        """Generate images and optionally send them to the user.

        Args:
            prompt: Final prompt sent to the image model.
            unified_msg_origin: Target session and usage scope.
            images_data: Optional reference images.
            aspect_ratio: Requested aspect ratio or unspecified marker.
            resolution: Requested resolution or unspecified marker.
            image_count: Requested sub-request count.
            task_id: Existing task ID, or ``None`` for a fallback task ID.
            is_usage_limit_admin: Whether usage limits are bypassed for display.
            auto_send: Whether to send generated images to the user directly.
            gif_requested: Whether the original input explicitly requested GIF.
            generator: Optional per-task generator; defaults to the executor's
                global generator.
            existing_result_paths: Existing output paths preserved across a
                plugin reload for a partially completed task.
            existing_result_count: Number of primary generated images already
                produced before reload.
        """
        active_generator = generator or self.generator
        if not active_generator or not active_generator.adapter:
            if task_id:
                self.task_manager.mark_generation_task_failed(
                    task_id, "生图生成器未初始化"
                )
                logger.warning(
                    f"{log_prefix('Task', task_id)} 生成器未初始化，任务提前结束"
                )
            return

        if not task_id:
            task_id = new_task_id()

        capabilities = active_generator.adapter.get_capabilities()
        task_log = log_prefix("Task", task_id)
        logger.debug(
            f"{task_log} 请求尺寸: 宽高比={safe_log_text(aspect_ratio)}，"
            f"分辨率={safe_log_text(resolution)}"
        )
        try:
            image_count = int(image_count)
        except (TypeError, ValueError):
            image_count = self.config_manager.default_image_count
        image_count = max(1, min(image_count, self.config_manager.max_image_count))
        if not (capabilities & ImageCapability.IMAGE_TO_IMAGE) and images_data:
            self.task_manager.mark_generation_task_failed(
                task_id, "当前适配器不支持参考图，已取消任务"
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

        images: list[ImageData] = []
        if images_data:
            for image in images_data:
                images.append(ensure_image_data(image))
        self.task_manager.update_generation_task_references(
            task_id,
            reference_image_count=len(images),
        )

        logger.debug(
            f"{task_log} 生图请求已规范化: 数量={image_count}张，参考图={len(images)}张，"
            f"宽高比={safe_log_text(final_ar or UNSPECIFIED_OPTION)}，"
            f"分辨率={safe_log_text(final_res or UNSPECIFIED_OPTION)}"
        )

        try:
            await self._do_generate_and_send(
                prompt,
                unified_msg_origin,
                images,
                final_ar,
                final_res,
                image_count,
                task_id,
                is_usage_limit_admin,
                auto_send,
                gif_requested=gif_requested,
                generator=active_generator,
                existing_result_paths=existing_result_paths,
                existing_result_count=existing_result_count,
            )
        except Exception:
            self.settle_generation_task_quota_once(task_id)
            raise

    def settle_generation_task_quota_once(
        self, task_id: str, *, actual_count: int | None = None
    ) -> None:
        """Persist usage and its receipt before marking task history settled."""
        record = self.task_manager.get_generation_task(task_id)
        if not record or record.quota_settled or record.quota_released:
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
        prompt: str,
        unified_msg_origin: str,
        images: list[ImageData],
        aspect_ratio: str | None,
        resolution: str | None,
        image_count: int,
        task_id: str,
        is_usage_limit_admin: bool,
        auto_send: bool = True,
        *,
        gif_requested: bool = False,
        generator: ImageGenerator | None = None,
        existing_result_paths: list[str] | None = None,
        existing_result_count: int = 0,
    ) -> None:
        """Execute generation logic and deliver results."""
        start_time = time.time()
        task_log = log_prefix("Task", task_id)
        skip_direct_delivery = not auto_send or not unified_msg_origin
        active_generator = generator or self.generator
        if not active_generator:
            logger.warning(f"{task_log} 生成器未初始化，跳过生成请求")
            self.task_manager.mark_generation_task_failed(task_id, "生图生成器未初始化")
            return
        logger.debug(
            f"{task_log} 调用生图适配器: 数量={image_count}张，参考图={len(images)}张，"
            f"宽高比={safe_log_text(aspect_ratio or UNSPECIFIED_OPTION)}，"
            f"分辨率={safe_log_text(resolution or UNSPECIFIED_OPTION)}"
        )

        preserved_paths = list(existing_result_paths or [])
        preserved_count = max(0, existing_result_count)
        remaining_count = max(0, image_count - preserved_count)

        used_models: list[str] = []
        if remaining_count > 0:
            converted_images = await active_generator.convert_reference_images(images)
            (
                new_file_paths,
                new_count,
                errors,
                used_models,
            ) = await self._generate_image_requests_concurrently(
                task_id=task_id,
                task_log=task_log,
                prompt=prompt,
                images=converted_images,
                aspect_ratio=aspect_ratio,
                resolution=resolution,
                image_count=image_count,
                gif_requested=gif_requested,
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
            self.task_manager.mark_generation_task_failed(task_id, error)
            if skip_direct_delivery:
                return
            sent = await self.context.send_message(
                unified_msg_origin,
                MessageChain().message(format_generation_failure_message(error)),
            )
            if sent:
                self.task_manager.mark_generation_task_delivered(task_id)
            return

        logger.debug(
            f"{task_log} 生成请求汇总: 耗时={duration:.2f}秒，"
            f"结果={generated_count}/{image_count}张，失败={len(errors)}项"
        )

        image_allowed, image_reason = await self.safety_auditor.audit_generated_images(
            prompt=prompt,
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
            )
            if skip_direct_delivery:
                return
            sent = await self.context.send_message(
                unified_msg_origin,
                MessageChain().message(f"❌ 图片内容审核未通过: {image_reason}"),
            )
            if sent:
                self.task_manager.mark_generation_task_delivered(task_id)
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

        task_record = self.task_manager.get_generation_task(task_id)
        if task_record and model_label:
            task_record.used_models = list(used_models) or [model_label]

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
            is_usage_limit_admin=is_usage_limit_admin,
            duration=duration,
            result_count=generated_count,
            task_id=task_id,
            quota_record=task_record,
            model=model_label,
        )

        task_record.runtime.approved = tuple(generated_file_paths)
        sent_batches, send_errors = await self._send_generated_images(
            task_record,
            generated_file_paths,
            info_message=info_message,
        )
        if send_errors:
            delivery_message = (
                f"图片已生成；已发送 {sent_batches} 批，"
                f"发送失败 {len(send_errors)} 批: {'; '.join(send_errors)}"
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

    async def send_artifacts(self, record, *, resend=False):
        paths = [a.path for a in record.artifacts if resend or a.delivery == "pending"]
        return await self._send_generated_images(record, paths, resend=resend)

    async def _send_generated_images(
        self,
        record,
        image_paths: list[str],
        *,
        resend: bool = False,
        info_message: str = "",
    ) -> tuple[int, list[str]]:
        """Send generated images in configured batches."""
        max_per_message = max(1, self.config_manager.max_images_per_message)
        total = len(image_paths)
        sent_batches = 0
        errors: list[str] = []
        for start in range(0, total, max_per_message):
            batch_paths = self.task_manager.claim_delivery(
                record, image_paths[start : start + max_per_message], resend=resend
            )
            if not batch_paths:
                continue
            chain = MessageChain()
            for file_path in batch_paths:
                chain.file_image(file_path)

            is_last_batch = start + max_per_message >= total
            if is_last_batch and info_message:
                chain.message("\n" + info_message)

            batch_index = start // max_per_message + 1
            try:
                sent = await self.context.send_message(record.unified_msg_origin, chain)
                self.task_manager.confirm_delivery(record, batch_paths, sent=bool(sent))
                if not sent:
                    raise RuntimeError("平台未确认发送")
                sent_batches += 1
            except Exception as exc:
                error_message = (
                    f"第 {batch_index} 批发送失败: {safe_log_error_body(exc, 160)}"
                )
                errors.append(error_message)
                logger.exception(f"{LOG} {error_message}")
        return sent_batches, errors

    async def _generate_image_requests_concurrently(
        self,
        *,
        task_id: str,
        task_log: str,
        prompt: str,
        images: list[ImageData],
        aspect_ratio: str | None,
        resolution: str | None,
        image_count: int,
        gif_requested: bool = False,
        generator: ImageGenerator | None = None,
        start_index: int = 1,
        initial_generated_count: int = 0,
    ) -> tuple[list[str], int, list[str], list[str]]:
        """Generate all requested images concurrently under request-level limits."""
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
            max(1, self.config_manager.max_concurrent_tasks),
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
                    GenerationRequest(
                        prompt=prompt,
                        images=images,
                        aspect_ratio=aspect_ratio,
                        resolution=resolution,
                        task_id=task_id,
                        batch_index=current_index,
                        batch_count=image_count,
                        gif_requested=gif_requested,
                        retry_status_callback=lambda retry_attempt, max_retry_attempts, current_index=current_index: (
                            self.task_manager.update_generation_task_retry_status(
                                task_id,
                                current_index=current_index,
                                retry_attempt=retry_attempt,
                                max_retry_attempts=max_retry_attempts,
                            )
                        ),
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

                    if result.error:
                        error_message = f"第 {current_index} 张生成失败: {result.error}"
                        errors.append(error_message)
                        self.task_manager.update_generation_task_item_result(
                            task_id,
                            index=current_index,
                            status="failed",
                            error=result.error,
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
                        )
                        log_failed_item = (
                            logger.warning if image_count > 1 else logger.debug
                        )
                        log_failed_item(f"{task_log} {error_message}")
                    else:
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
        request: GenerationRequest,
    ) -> GenerationResult:
        """Provider waits precede the global HTTP permit."""
        cfg = active_generator.adapter_config
        record = None
        if cfg:
            name = (
                ("group:" + cfg.extra["schedule_group"])
                if cfg.extra.get("schedule_group")
                else "provider:" + cfg.name
            )
            group = self.groups.setdefault(name, Group())
            if request.task_id:
                record = self.task_manager.get_generation_task(request.task_id)
                if record and record.model == ImageGeneratorPool.model_key(cfg):
                    request.native_size = record.native_size
            if cfg.type.value == "custom_http" and request.task_id and record:
                request.remote = record.remote_jobs.setdefault(
                    str(request.batch_index), {}
                )
                request.checkpoint = self.task_manager.checkpoint_remote
                request.preserving = (
                    self.task_manager.is_preserving_active_tasks_for_reload
                )
            request.dispatch = Dispatch(group, cfg.extra, self.request_semaphore)
        attempt = None
        if cfg and request.task_id and record and request.batch_index in record.items:
            attempt = GenerationAttempt(
                ImageGeneratorPool.model_key(cfg), request.native_size or ""
            )
            record.items[request.batch_index].attempts.append(attempt)
        try:
            result = await active_generator.generate_preconverted(
                request, images=request.images
            )
        except asyncio.CancelledError:
            if attempt:
                attempt.state = "cancelled"
            raise
        except Exception:
            if attempt:
                attempt.state = "failed"
            raise
        if attempt:
            attempt.state = (
                "succeeded"
                if result and result.images and not result.error
                else "failed"
            )
        return result

    async def _generate_one_image_request(
        self,
        request: GenerationRequest,
        *,
        generator: ImageGenerator | None = None,
    ) -> tuple[GenerationResult | None, str]:
        """Run one adapter generation request with optional cross-channel/fallback retry."""
        active_generator = generator or self.generator
        if not active_generator:
            return None, ""

        primary_key = (
            ImageGeneratorPool.model_key(active_generator.adapter_config)
            if active_generator.adapter_config
            else ""
        )
        primary_result = await self._run_generator_request(active_generator, request)
        if primary_result and primary_result.stop_failover:
            return primary_result, primary_key
        if primary_result and not primary_result.error and primary_result.images:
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

        candidates = self.config_manager.resolve_failover_candidates(primary_key)
        if not candidates:
            return primary_result, primary_key

        task_log = log_prefix("Task", request.task_id)
        primary_error = (
            primary_result.error
            if primary_result and primary_result.error
            else "模型未返回图片"
        )
        attempt_errors = [f"{primary_key}: {primary_error}"]

        from ..routing.catalog import incompatible, select_size

        strict_edit = bool(record and record.strict_edit)
        for cand_key, reason, cand_cfg in candidates:
            profile = self.config_manager.catalog.get(cand_key)
            if strict_edit and not profile:
                continue
            native_size = ""
            if profile:
                if incompatible(
                    profile,
                    len(request.images),
                    request.gif_requested,
                    request.aspect_ratio,
                    request.resolution,
                    edit=strict_edit,
                ):
                    continue
                native_size = select_size(
                    profile, request.aspect_ratio, request.resolution
                )
            cand_gen = self.generator_pool.get_or_create(cand_cfg)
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

            cand_request = GenerationRequest(
                prompt=request.prompt,
                images=request.images,
                native_size=native_size,
                aspect_ratio=(
                    request.aspect_ratio
                    if (cand_caps & ImageCapability.ASPECT_RATIO)
                    else None
                ),
                resolution=(
                    request.resolution
                    if (cand_caps & ImageCapability.RESOLUTION)
                    else None
                ),
                task_id=request.task_id,
                batch_index=request.batch_index,
                batch_count=request.batch_count,
                retry_status_callback=request.retry_status_callback,
                gif_requested=request.gif_requested,
            )
            cand_result = await self._run_generator_request(cand_gen, cand_request)
            if cand_result and cand_result.stop_failover:
                return cand_result, cand_key
            if cand_result and not cand_result.error and cand_result.images:
                logger.info(f"{task_log} {reason_label}成功: {safe_log_text(cand_key)}")
                return cand_result, cand_key

            cand_err = (
                cand_result.error
                if cand_result and cand_result.error
                else "模型未返回图片"
            )
            attempt_errors.append(f"{cand_key}: {cand_err}")

        return (
            GenerationResult(images=None, error="；".join(attempt_errors)),
            primary_key,
        )
