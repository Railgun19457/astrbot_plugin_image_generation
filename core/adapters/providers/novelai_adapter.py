from __future__ import annotations

import base64
import io
import json
import math
import re
import time
import zipfile
from typing import Any, ClassVar
from urllib.parse import urlsplit

from astrbot.api import logger
from PIL import Image, ImageOps

from ...shared.logging import safe_log_error_body
from ...shared.nai_reference import (
    CHARACTER_REFERENCE_CAPTION,
    CHARACTER_REFERENCE_STRENGTH,
    OUTFIT_REFERENCE_CAPTION,
    normalize_outfit_strength,
)
from ...shared.resolution import (
    NOVELAI_MAX_STEPS,
    parse_pixel_resolution,
    resolve_novelai_canvas,
    validate_novelai_pixel_size,
    validate_novelai_target_canvas,
)
from ...shared.types import (
    AdapterConfig,
    AdapterRequest,
    GenerationResult,
    ImageCapability,
)
from ..base import BaseImageAdapter

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
NAI_MAX_RESPONSE_BYTES = 64 * 1024 * 1024
NAI_MAX_PNG_BYTES = 32 * 1024 * 1024

# NovelAI V5 reference canvas buckets.  The V5 client center-crops/scales
# references to the closest aspect bucket instead of accepting arbitrary sizes.
_V5_PORTRAIT_BUCKETS = (
    [(256, h) for h in range(4096, 3327, -64)]
    + [(320, h) for h in range(3264, 2751, -64)]
    + [(384, h) for h in range(2688, 2367, -64)]
    + [(448, h) for h in range(2304, 2111, -64)]
    + [(512, h) for h in range(2048, 1855, -64)]
    + [(576, h) for h in range(1792, 1663, -64)]
    + [
        (640, 1600),
        (640, 1536),
        (704, 1472),
        (704, 1408),
        (768, 1344),
        (768, 1280),
        (832, 1216),
        (896, 1152),
        (960, 1088),
    ]
)
NAI_V5_REFERENCE_BUCKETS = tuple(
    _V5_PORTRAIT_BUCKETS
    + [(1024, 1024)]
    + [(h, w) for w, h in reversed(_V5_PORTRAIT_BUCKETS)]
)
_NAI_V5_BUCKET_SET = set(NAI_V5_REFERENCE_BUCKETS)
NAI_V5_MAX_REFERENCES = 16


class NovelAIAdapter(BaseImageAdapter):
    """NovelAI V5 Full adapter for a user-configured compatible image endpoint."""

    DEFAULT_MODEL = "nai-diffusion-5-full"
    ACTION = "generate"
    PARAMS_VERSION = 4
    STEPS = 28
    SCALE = 6.0
    SAMPLER = "k_euler_ancestral"
    NOISE_SCHEDULE = "karras"
    N_SAMPLES = 1

    RESOLUTION_SIZES: ClassVar[dict[str, tuple[int, int]]] = {
        "832×1216": (832, 1216),
        "1216×832": (1216, 832),
        "1024×1024": (1024, 1024),
        "512×768": (512, 768),
        "768×512": (768, 512),
        "1344×768": (1344, 768),
        "768×1344": (768, 1344),
    }
    DEFAULT_SIZE = (832, 1216)
    DEFAULT_IMG2IMG_STRENGTH = 0.55

    def __init__(self, config: AdapterConfig):
        super().__init__(config)
        # Even direct construction must never repeat a paid submission.
        self.max_retry_attempts = 1

    def get_capabilities(self) -> ImageCapability:
        """Return configured NovelAI capabilities."""
        return self._get_configured_capabilities()

    def _endpoint_url(self) -> str:
        """Resolve the full generate-image endpoint from the configured base URL."""
        base = str(self.base_url or "").strip().rstrip("/")
        parsed = urlsplit(base)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("请先配置有效的 NovelAI 兼容接口地址（HTTP/HTTPS）")
        if parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError("NovelAI 接口地址不能包含账号密码、查询参数或片段")
        if base.endswith("/ai/generate-image"):
            return base
        if base.endswith("/generate-image"):
            return base
        if base.endswith("/ai"):
            return base + "/generate-image"
        return base + "/ai/generate-image"

    def _resolve_size(self, request: AdapterRequest) -> tuple[int, int]:
        """Resolve the final NAI canvas using the shared source-aware policy.

        A pre-resolved target_canvas is authoritative.  Otherwise the shared
        resolver applies user > LLM > preset > global > adapter priority, so
        a low-priority default resolution can never overwrite a higher-priority
        explicit aspect ratio.  Reference image dimensions never enter here.
        """
        if request.native_size:
            size = parse_pixel_resolution(request.native_size)
            if size is None:
                raise ValueError("NovelAI 原生尺寸无效")
            if error := validate_novelai_pixel_size(*size):
                raise ValueError(error)
            return size

        if request.target_canvas:
            canvas, error = validate_novelai_target_canvas(request.target_canvas)
            if error or canvas is None:
                raise ValueError(error or "NovelAI target_canvas 无效")
            return canvas.width, canvas.height

        canvas, error = resolve_novelai_canvas(
            aspect_ratio=request.aspect_ratio,
            resolution=request.resolution,
            size_sources=request.size_sources,
        )
        if error or canvas is None:
            raise ValueError(error or "NovelAI 画幅解析失败")
        return canvas.width, canvas.height

    def _img2img_strength(self) -> float:
        try:
            value = float(
                self.config.extra.get("img2img_strength", self.DEFAULT_IMG2IMG_STRENGTH)
            )
        except (TypeError, ValueError):
            value = self.DEFAULT_IMG2IMG_STRENGTH
        if not math.isfinite(value):
            value = self.DEFAULT_IMG2IMG_STRENGTH
        return max(0.05, min(0.95, value))

    def _prepare_v5_reference_image(
        self,
        data: bytes,
        task_id: str | None = None,
    ) -> bytes:
        """Fit a precise reference image to the closest V5 aspect bucket."""
        if not data:
            raise ValueError("NovelAI 精准参考图数据为空")
        try:
            with Image.open(io.BytesIO(data)) as opened:
                opened.seek(0)
                if opened.size in _NAI_V5_BUCKET_SET:
                    return data
                if opened.mode in {"RGBA", "LA", "PA"} or "transparency" in opened.info:
                    image = opened.convert("RGBA")
                else:
                    image = opened.convert("RGB")
            log_ratio = math.log(image.width / image.height)
            width, height = min(
                NAI_V5_REFERENCE_BUCKETS,
                key=lambda size: abs(log_ratio - math.log(size[0] / size[1])),
            )
            if image.size == (width, height):
                return data
            scale = max(width / image.width, height / image.height)
            scaled_width = max(math.floor(image.width * scale + 0.5), width)
            scaled_height = max(math.floor(image.height * scale + 0.5), height)
            left = (scaled_width - width) // 2
            top = (scaled_height - height) // 2
            box = (
                left * image.width / scaled_width,
                top * image.height / scaled_height,
                (left + width) * image.width / scaled_width,
                (top + height) * image.height / scaled_height,
            )
            fitted = image.resize(
                (width, height),
                Image.Resampling.LANCZOS,
                box=box,
            )
            output = io.BytesIO()
            fitted.save(output, format="PNG")
            logger.debug(
                f"{self._get_log_prefix(task_id)} "
                f"NovelAI 精准参考图按 V5 bucket 裁切: "
                f"{image.width}×{image.height} → {width}×{height}"
            )
            return output.getvalue()
        except Exception as exc:
            raise ValueError(
                "NovelAI 精准参考图处理失败: " + safe_log_error_body(exc, 160)
            ) from exc

    def _prepare_img2img_source(
        self,
        data: bytes,
        target_width: int,
        target_height: int,
        task_id: str | None = None,
    ) -> bytes:
        """Center-crop and resize the img2img source to the selected size.

        NovelAI img2img resizes the source image to the requested width/height
        before sampling. If the source aspect ratio differs from the selected
        output size, sending it unchanged stretches the source (making the
        result look flattened/warped). Output size itself always comes from the
        selected resolution, never from the reference image dimensions.
        """
        try:
            with Image.open(io.BytesIO(data)) as opened:
                opened.seek(0)
                if opened.mode != "RGB":
                    image = opened.convert("RGB")
                else:
                    image = opened.copy()
            original_size = image.size
            if original_size == (target_width, target_height):
                return data
            fitted = ImageOps.fit(
                image,
                (target_width, target_height),
                method=Image.Resampling.LANCZOS,
                centering=(0.5, 0.5),
            )
            output = io.BytesIO()
            fitted.save(output, format="PNG")
            logger.info(
                f"{self._get_log_prefix(task_id)} "
                f"NovelAI img2img 参考图按目标画幅居中裁切："
                f"{original_size[0]}×{original_size[1]} → "
                f"{target_width}×{target_height}（不拉伸变形）"
            )
            return output.getvalue()
        except Exception as exc:
            raise ValueError(
                "NovelAI img2img 参考图处理失败: " + safe_log_error_body(exc, 160)
            ) from exc

    def _quality_prompt(self, prompt: str) -> str:
        """Apply the selected V5 quality preset without rewriting raw tags."""
        preset = (
            str(self.config.extra.get("quality_preset") or "standard").strip().lower()
        )
        if preset == "none":
            return prompt
        if preset not in {"standard", "light"}:
            raise ValueError("NovelAI 画质预设无效")
        tags = [
            "very aesthetic",
            "masterpiece" if preset == "standard" else "amazing quality",
        ]
        # Official V5 Text: syntax must be the final literal suffix. Do not
        # insert 'no text' when the caller explicitly asks for rendered text.
        text_suffix = re.search(r"(?i)(?<![\w])text\s*:", prompt)
        if text_suffix:
            base = prompt[: text_suffix.start()].rstrip(" ,")
            return (
                ", ".join([base, *tags] if base else tags)
                + " "
                + prompt[text_suffix.start() :]
            )
        return prompt.rstrip(" ,") + ", " + ", ".join([*tags, "no text"])

    def _reference_mode(self, request: AdapterRequest) -> str:
        """Per-request explicit mode wins; old entry points use provider default."""
        mode = str(request.reference_mode or "").strip().lower()
        explicit = mode not in {"", "auto"}
        if not explicit:
            mode = (
                str(self.config.extra.get("reference_mode") or "precise")
                .strip()
                .lower()
            )
        if mode in {"precise", "nai_precise"}:
            return "nai_precise"
        if mode in {"img2img", "nai_img2img"}:
            if not request.images and not explicit:
                return "nai_precise"  # provider default must not affect text-to-image
            if len(request.images) != 1:
                raise ValueError("NovelAI 图生图需要且仅允许一张参考底图")
            return "nai_img2img"
        raise ValueError("NovelAI 参考模式无效")

    def _build_payload(self, request: AdapterRequest) -> dict[str, Any]:
        """Build the NAI V5 JSON body."""
        if request.gif_requested:
            raise ValueError("NovelAI V5 基础适配器不支持 GIF")
        prompt = str(request.prompt or "").strip()
        if not prompt:
            raise ValueError("NovelAI 提示词不能为空")
        prompt = self._quality_prompt(prompt)
        reference_mode = self._reference_mode(request)
        negative = request.negative_prompt
        if negative is None:
            negative = str(self.config.extra.get("negative_prompt") or "")
        width, height = self._resolve_size(request)
        parameters: dict[str, Any] = {
            "params_version": self.PARAMS_VERSION,
            "width": width,
            "height": height,
            "steps": min(self.STEPS, NOVELAI_MAX_STEPS),
            "scale": self.SCALE,
            "sampler": self.SAMPLER,
            "noise_schedule": self.NOISE_SCHEDULE,
            "n_samples": self.N_SAMPLES,
            "negative_prompt": str(negative or ""),
            # Apply the V5 preset locally exactly once; do not ask the server
            # to append an additional automatic quality preset.
            "qualityToggle": False,
        }
        action = self.ACTION
        if request.images and reference_mode == "nai_img2img":
            try:
                requested_outfit = int(request.outfit_reference_count or 0)
            except (TypeError, ValueError):
                requested_outfit = 0
            if requested_outfit > 0:
                raise ValueError(
                    "Outfit Reference 仅支持精准参考模式，不能与图生图同时使用"
                )
        if request.images and reference_mode != "nai_img2img":
            # NAI defaults to Precise Reference; explicit img2img is opt-in.
            # Every explicit extra reference is retained in precise mode.
            if len(request.images) > NAI_V5_MAX_REFERENCES:
                raise ValueError(
                    f"NovelAI V5 最多支持 {NAI_V5_MAX_REFERENCES} 张参考图，"
                    f"当前 {len(request.images)} 张"
                )
            reference_payloads: list[str] = []
            for image in request.images:
                if not image.data:
                    raise ValueError("NovelAI 精准参考图数据为空")
                prepared = self._prepare_v5_reference_image(image.data, request.task_id)
                reference_payloads.append(base64.b64encode(prepared).decode("ascii"))
            image_count = len(reference_payloads)
            try:
                outfit_count = int(request.outfit_reference_count or 0)
            except (TypeError, ValueError):
                raise ValueError("NovelAI 服装参考数量无效") from None
            if outfit_count < 0 or outfit_count > image_count:
                raise ValueError(
                    "NovelAI 服装参考数量超出参考图数量，无法对齐参考元数据"
                )
            outfit_strength = 1.0
            if outfit_count:
                outfit_strength, outfit_error = normalize_outfit_strength(
                    request.outfit_reference_strength
                )
                if outfit_error:
                    raise ValueError(outfit_error)
                outfit_strength = float(outfit_strength)
            character_count = image_count - outfit_count
            descriptions = []
            strengths = []
            for index in range(image_count):
                if index >= character_count:
                    caption = OUTFIT_REFERENCE_CAPTION
                    strengths.append(outfit_strength)
                else:
                    caption = CHARACTER_REFERENCE_CAPTION
                    strengths.append(CHARACTER_REFERENCE_STRENGTH)
                descriptions.append(
                    {
                        "caption": {
                            "base_caption": caption,
                            "char_captions": [],
                        }
                    }
                )
            parameters.update(
                {
                    "director_reference_images": reference_payloads,
                    "director_reference_descriptions": descriptions,
                    "director_reference_strength_values": strengths,
                    "director_reference_secondary_strength_values": [0.0] * image_count,
                    "director_reference_information_extracted": [1.0] * image_count,
                }
            )
            action = "generate"
        elif request.images:
            source = request.images[0]
            if not source.data:
                raise ValueError("NovelAI 参考图数据为空")
            img2img_source = self._prepare_img2img_source(
                source.data, width, height, request.task_id
            )
            strength = self._img2img_strength()
            parameters.update(
                {
                    "image": base64.b64encode(img2img_source).decode("ascii"),
                    "strength": strength,
                    "noise": 0.0,
                    "img2img": {"color_correct": True, "strength": strength},
                }
            )
            action = "img2img"
        return {
            "input": prompt,
            "model": self.model or self.DEFAULT_MODEL,
            "action": action,
            "parameters": parameters,
        }

    def _pre_generate(self, request: AdapterRequest) -> GenerationResult | None:
        """Validate payload construction before sending or retrying."""
        try:
            self._endpoint_url()
            self._build_payload(request)
        except ValueError as exc:
            return GenerationResult.terminal(str(exc), "validation")
        return None

    @staticmethod
    def _error_from_json(data: bytes) -> str:
        """Extract a short error message from a JSON error response."""
        try:
            parsed = json.loads(data.decode("utf-8", "replace"))
        except Exception:  # noqa: BLE001
            return ""
        if not isinstance(parsed, dict):
            return ""
        error = parsed.get("error")
        if isinstance(error, dict):
            error = error.get("message") or error.get("code")
        message = error or parsed.get("message") or parsed.get("detail")
        return str(message or "").strip()

    def _extract_png_images(
        self, data: bytes, task_id: str | None = None
    ) -> list[bytes]:
        """Extract PNG images from the NAI ZIP response."""
        if not data or len(data) > NAI_MAX_RESPONSE_BYTES:
            return []

        def valid_png(payload: bytes) -> bool:
            if (
                not payload.startswith(PNG_SIGNATURE)
                or len(payload) > NAI_MAX_PNG_BYTES
            ):
                return False
            try:
                with Image.open(io.BytesIO(payload)) as image:
                    # A paid result must be a decodable normal-size PNG. Keep
                    # modest slack for provider variants, not unbounded pixels.
                    if (
                        image.format != "PNG"
                        or image.width * image.height > 4 * 1024 * 1024
                    ):
                        return False
                    image.verify()
                with Image.open(io.BytesIO(payload)) as image:
                    image.load()
                return True
            except Exception:  # noqa: BLE001
                return False

        if data.startswith(PNG_SIGNATURE):
            return [data] if valid_png(data) else []
        if zipfile.is_zipfile(io.BytesIO(data)):
            images: list[bytes] = []
            total = 0
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as archive:
                    for info in sorted(
                        archive.infolist(), key=lambda item: item.filename
                    ):
                        if info.is_dir() or not info.filename.lower().endswith(".png"):
                            continue
                        if (
                            info.file_size > NAI_MAX_PNG_BYTES
                            or total + info.file_size > NAI_MAX_RESPONSE_BYTES
                        ):
                            continue
                        total += info.file_size
                        try:
                            payload = archive.read(info)
                        except Exception as exc:  # noqa: BLE001
                            logger.warning(
                                f"{self._get_log_prefix(task_id)} 读取 NAI ZIP 条目失败: "
                                f"{safe_log_error_body(exc, 160)}"
                            )
                            continue
                        if valid_png(payload):
                            images.append(payload)
            except (zipfile.BadZipFile, OSError, ValueError):
                return []
            return images
        return []

    @staticmethod
    async def _read_limited_response(response: Any) -> bytes:
        """Read the paid response once, with a cap before ZIP/PNG parsing."""
        data = bytearray()
        async for chunk in response.content.iter_chunked(64 * 1024):
            if len(data) + len(chunk) > NAI_MAX_RESPONSE_BYTES:
                raise ValueError("NovelAI 响应体超过安全大小限制")
            data.extend(chunk)
        return bytes(data)

    async def _generate_once(self, request: AdapterRequest) -> GenerationResult:
        """Send one NAI V5 generation request and extract returned PNG data."""
        start_time = time.time()
        try:
            endpoint = self._endpoint_url()
            payload = self._build_payload(request)
        except ValueError as exc:
            return GenerationResult.terminal(str(exc), "validation")
        request_params = payload.get("parameters") or {}
        if request.images and payload.get("action") != "img2img":
            try:
                outfit_count = int(request.outfit_reference_count or 0)
            except (TypeError, ValueError):
                outfit_count = 0
            outfit_count = max(0, min(outfit_count, len(request.images)))
            character_count = len(request.images) - outfit_count
            mode_parts = []
            if character_count:
                mode_parts.append(f"character×{character_count}")
            if outfit_count:
                display_strength, _ = normalize_outfit_strength(
                    request.outfit_reference_strength
                )
                mode_parts.append(
                    f"outfit×{outfit_count}(strength={display_strength:g})"
                )
            request_mode = "+".join(mode_parts) or "character×0"
        elif payload.get("action") == "img2img":
            request_mode = "img2img"
        else:
            request_mode = "text2img"
        logger.info(
            f"{self._get_log_prefix(request.task_id)} "
            f"NovelAI 请求尺寸={request_params.get('width')}×{request_params.get('height')}，"
            f"模式={request_mode}，steps={request_params.get('steps')}，"
            f"CFG={request_params.get('scale')}"
        )
        headers = {
            "Authorization": f"Bearer {self._get_current_api_key()}",
            "Content-Type": "application/json",
            "Accept": "application/zip, image/png, application/json",
        }
        self._log_request_overview(request, endpoint, payload=payload)
        self._log_debug_json("请求", payload, request.task_id)
        try:
            async with self._get_session().post(
                endpoint,
                json=payload,
                headers=headers,
                proxy=self.proxy,
                timeout=self._get_timeout(),
                allow_redirects=False,
            ) as response:
                duration = time.time() - start_time
                self._log_response_status(request, response.status, duration)
                data = await self._read_limited_response(response)
                if response.status != 200:
                    error_text = data.decode("utf-8", "replace")
                    self._log_api_error(request, response.status, duration, error_text)
                    result = GenerationResult.terminal(
                        self._format_api_error_message(response.status, error_text),
                        "provider",
                    )
                    result.http_status = response.status
                    return result
        except Exception as exc:  # noqa: BLE001
            duration = time.time() - start_time
            self._log_request_exception(request, duration, exc)
            return GenerationResult.terminal(
                safe_log_error_body(exc, 200) or type(exc).__name__,
                "submission_unknown",
            )

        images = self._extract_png_images(data, request.task_id)
        if images:
            return GenerationResult(images=images)
        detail = self._error_from_json(data)
        if detail:
            message = f"NovelAI 返回错误: {safe_log_error_body(detail, 300)}"
        else:
            message = "NovelAI 响应无效: 未找到包含 PNG 的 ZIP 数据"
        logger.warning(f"{self._get_log_prefix(request.task_id)} {message}")
        return GenerationResult.terminal(message, "submission_unknown")


__all__ = ("NovelAIAdapter",)
