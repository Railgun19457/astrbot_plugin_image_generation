from __future__ import annotations

import base64
import time
from typing import Any, ClassVar

from astrbot.api import logger

from ...adapters.base import BaseImageAdapter
from ...shared.constants import SILICONFLOW_DEFAULT_BASE_URL, UNSPECIFIED_OPTION
from ...shared.logging import (
    safe_log_error_body,
    safe_log_mapping,
    safe_log_url,
)
from ...shared.types import (
    GenerationRequest,
    GenerationResult,
    ImageCapability,
    ImageData,
)


class SiliconFlowAdapter(BaseImageAdapter):
    """SiliconFlow image generation adapter."""

    DEFAULT_BASE_URL = SILICONFLOW_DEFAULT_BASE_URL

    KOLORS_IMAGE_SIZE_MAP: ClassVar[dict[str, str]] = {
        "1:1": "1024x1024",
        "3:4": "960x1280",
        "4:5": "960x1280",
        "1:2": "720x1440",
        "9:16": "720x1280",
        "2:3": "768x1024",
        "3:2": "1024x768",
        "4:3": "1024x768",
        "5:4": "1024x768",
        "16:9": "1280x720",
        "21:9": "1280x720",
    }
    QWEN_IMAGE_SIZE_MAP: ClassVar[dict[str, str]] = {
        "1:1": "1328x1328",
        "16:9": "1664x928",
        "9:16": "928x1664",
        "4:3": "1472x1140",
        "3:4": "1140x1472",
        "3:2": "1584x1056",
        "2:3": "1056x1584",
        "4:5": "1140x1472",
        "5:4": "1472x1140",
        "21:9": "1664x928",
    }

    def get_capabilities(self) -> ImageCapability:
        """Return adapter capabilities."""
        return self._get_configured_capabilities()

    async def _generate_once(self, request: GenerationRequest) -> GenerationResult:
        """Execute one image generation request."""
        start_time = time.time()
        payload = self._build_payload(request)
        session = self._get_session()

        base = self.base_url or self.DEFAULT_BASE_URL
        url = f"{base.rstrip('/')}/v1/images/generations"
        headers = {
            "Authorization": f"Bearer {self._get_current_api_key()}",
            "Content-Type": "application/json",
        }

        self._log_request_overview(request, url, payload=payload)
        self._log_debug_json("请求", payload, request.task_id)

        try:
            async with session.post(
                url,
                json=payload,
                headers=headers,
                proxy=self.proxy,
                timeout=self._get_timeout(),
            ) as resp:
                duration = time.time() - start_time
                self._log_response_status(request, resp.status, duration)
                if resp.status != 200:
                    error_text = await resp.text()
                    self._log_debug_json_text("响应", error_text, request.task_id)
                    self._log_api_error(request, resp.status, duration, error_text)
                    return GenerationResult(
                        error=self._format_api_error_message(resp.status, error_text)
                    )

                data = await self._read_response_json(resp, request.task_id)
                return await self._extract_images(data, request.task_id)
        except Exception as exc:  # noqa: BLE001
            duration = time.time() - start_time
            self._log_request_exception(request, duration, exc)
            return GenerationResult(error=safe_log_error_body(exc))

    def _build_payload(self, request: GenerationRequest) -> dict[str, Any]:
        """Build the SiliconFlow image generation request payload."""
        payload: dict[str, Any] = {
            "model": self._model_name(),
            "prompt": request.prompt,
        }

        self._add_extra_options(payload)

        if not self._is_qwen_edit_model():
            image_size = self._resolve_image_size(request)
            if image_size:
                payload["image_size"] = image_size

        if request.images:
            self._add_images(payload, request.images, request.task_id)

        return payload

    def _add_extra_options(self, payload: dict[str, Any]) -> None:
        """Add optional SiliconFlow generation parameters."""
        extra = self.config.extra

        if negative_prompt := str(extra.get("negative_prompt") or "").strip():
            payload["negative_prompt"] = negative_prompt

        steps = self._coerce_int(
            extra.get("num_inference_steps"), min_value=1, max_value=100
        )
        if steps is not None:
            payload["num_inference_steps"] = steps

        guidance_scale = self._coerce_float(
            extra.get("guidance_scale"), min_value=0, max_value=20
        )
        if guidance_scale is not None:
            payload["guidance_scale"] = guidance_scale

    def _resolve_image_size(self, request: GenerationRequest) -> str | None:
        """Resolve SiliconFlow image_size from model and aspect ratio."""
        if not request.aspect_ratio or request.aspect_ratio == UNSPECIFIED_OPTION:
            return None
        aspect_ratio = request.aspect_ratio

        if self._is_qwen_image_model():
            return self.QWEN_IMAGE_SIZE_MAP.get(aspect_ratio, "1328x1328")
        return self.KOLORS_IMAGE_SIZE_MAP.get(aspect_ratio, "1024x1024")

    def _add_images(
        self, payload: dict[str, Any], images: list[ImageData], task_id: str | None
    ) -> None:
        """Add reference images as SiliconFlow-supported data URLs."""
        max_images = 3 if self._is_qwen_edit_model() else 1
        if len(images) > max_images:
            logger.debug(
                f"{self._get_log_prefix(task_id)} 当前模型最多使用 {max_images} 张参考图，已忽略多余图片"
            )

        field_names = ("image", "image2", "image3")
        for field_name, image in zip(field_names, images[:max_images], strict=False):
            mime_type = image.mime_type or "image/png"
            b64_data = base64.b64encode(image.data).decode("ascii")
            payload[field_name] = f"data:{mime_type};base64,{b64_data}"

    async def _extract_images(
        self, response: dict[str, Any], task_id: str | None = None
    ) -> GenerationResult:
        """Extract and download image bytes from a SiliconFlow response."""
        prefix = self._get_log_prefix(task_id)
        image_items = response.get("images")
        if not isinstance(image_items, list):
            return GenerationResult(
                error=f"响应中未找到 images 字段: {safe_log_mapping(response)}"
            )

        images: list[bytes] = []
        for item in image_items:
            if not isinstance(item, dict):
                continue

            if b64_json := item.get("b64_json"):
                try:
                    images.append(base64.b64decode(str(b64_json)))
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        f"{prefix} Base64 解码失败: {safe_log_error_body(exc)}"
                    )
                continue

            url = item.get("url")
            if not isinstance(url, str) or not url:
                logger.warning(
                    f"{prefix} 无法从响应项中提取图片: {safe_log_mapping(item)}"
                )
                continue

            if url.startswith("data:image/"):
                if data := self._decode_data_url(url, task_id):
                    images.append(data)
                continue

            if data := await self._download_image(url, task_id):
                images.append(data)

        if not images:
            return GenerationResult(error="未找到有效的图片数据")
        return GenerationResult(images=images)

    async def _download_image(
        self, url: str, task_id: str | None = None
    ) -> bytes | None:
        """Download a temporary image URL returned by SiliconFlow."""
        prefix = self._get_log_prefix(task_id)
        try:
            async with self._get_session().get(
                url, proxy=self.proxy, timeout=self._get_download_timeout()
            ) as resp:
                if resp.status == 200:
                    return await resp.read()
                logger.error(
                    f"{prefix} 下载图像失败 ({resp.status}): {safe_log_url(url)}"
                )
        except Exception as exc:  # noqa: BLE001
            logger.error(f"{prefix} 下载图像异常: {safe_log_error_body(exc)}")
        return None

    def _decode_data_url(self, url: str, task_id: str | None = None) -> bytes | None:
        """Decode an image data URL."""
        if ";base64," not in url:
            return None
        try:
            _, _, data_part = url.partition(";base64,")
            return base64.b64decode(data_part)
        except Exception as exc:  # noqa: BLE001
            prefix = self._get_log_prefix(task_id)
            logger.warning(f"{prefix} Data URL 解码失败: {safe_log_error_body(exc)}")
            return None

    def _is_qwen_image_model(self) -> bool:
        """Return whether the active model is in the Qwen-Image family."""
        return "qwen-image" in self._model_name().lower()

    def _is_qwen_edit_model(self) -> bool:
        """Return whether the active model is a Qwen image editing model."""
        model = self._model_name().lower()
        return "qwen-image-edit" in model

    def _model_name(self) -> str:
        """Return the active model name."""
        return self.model or "Kwai-Kolors/Kolors"

    def _coerce_int(self, value: Any, *, min_value: int, max_value: int) -> int | None:
        """Safely coerce an integer setting."""
        if value in (None, "") or isinstance(value, bool):
            return None
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return max(min_value, min(max_value, parsed))

    def _coerce_float(
        self, value: Any, *, min_value: float, max_value: float
    ) -> float | None:
        """Safely coerce a float setting."""
        if value in (None, "") or isinstance(value, bool):
            return None
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        return max(min_value, min(max_value, parsed))
