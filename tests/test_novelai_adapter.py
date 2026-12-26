from __future__ import annotations
import asyncio
import io
import zipfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from PIL import Image
from astrbot_plugin_image_generation.adapter.novelai_adapter import (
    NAI_V5_MAX_REFERENCES, NAI_V5_REFERENCE_BUCKETS, NovelAIAdapter,
)
from astrbot_plugin_image_generation.core.adapters.generator import ImageGenerator
from astrbot_plugin_image_generation.core.config.manager import ConfigManager
from astrbot_plugin_image_generation.core.generation.executor import GenerationExecutor
from astrbot_plugin_image_generation.core.shared.types import (
    AdapterConfig, AdapterType, GenerationRequest, GenerationResult, ImageData,
)

def _png(size=(300, 200), color=(20, 40, 60)) -> bytes:
    image = Image.new("RGB", size, color)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()

class AdapterPayloadTests(unittest.TestCase):
    def setUp(self):
        self.cfg = AdapterConfig(
            type=AdapterType.NOVELAI,
            name="novelai",
            base_url="https://nai.invalid/ai/generate-image",
            api_keys=["unit-test-key-not-real"],
            model="nai-diffusion-5-full",
            available_models=["nai-diffusion-5-full"],
            capability_options={
                "text_to_image": True,
                "image_to_image": True,
                "resolution": True,
            },
            max_retry_attempts=3,
            extra={
                "img2img_strength": 0.55,
                "quality_preset": "standard",
                "negative_prompt": "",
            },
        )
        self.adapter = NovelAIAdapter(self.cfg)

    def test_text2img_payload_common(self):
        payload = self.adapter._build_payload(
            GenerationRequest(
                prompt="raw prompt",
                negative_prompt="raw negative",
                resolution="1024×1024",
            )
        )
        self.assertEqual(payload["action"], "generate")
        params = payload["parameters"]
        self.assertIs(params["qualityToggle"], False)
        self.assertEqual(params["negative_prompt"], "raw negative")
        self.assertNotIn("director_reference_images", params)
        self.assertEqual(params["width"], 1024)
        self.assertEqual(params["height"], 1024)

    def test_quality_preset_controls_actual_post_payload(self):
        posted = []
        png = _png()
        class Response:
            status = 200
            class content:
                @staticmethod
                async def iter_chunked(size):
                    yield png
        class Context:
            async def __aenter__(self): return Response()
            async def __aexit__(self, *args): return False
        class Session:
            def post(self, url, **kwargs):
                posted.append(kwargs["json"])
                return Context()
        self.adapter._get_session = lambda: Session()
        for preset in ("standard", "light", "none"):
            self.cfg.extra["quality_preset"] = preset
            result = asyncio.run(self.adapter.generate(GenerationRequest(prompt="mountain")))
            self.assertEqual(result.images, [png])
        self.assertEqual([p["input"] for p in posted], [
            "mountain, very aesthetic, masterpiece, no text",
            "mountain, very aesthetic, amazing quality, no text",
            "mountain",
        ])
        self.assertTrue(all(not p["parameters"]["qualityToggle"] for p in posted))
        self.cfg.extra["quality_preset"] = "standard"
        prompt = self.adapter._build_payload(GenerationRequest(prompt="sign, Text: Hello, world"))["input"]
        self.assertEqual(prompt, "sign, very aesthetic, masterpiece Text: Hello, world")
        self.cfg.extra["quality_preset"] = "none"
        raw = "1.25::landscape::, Text: Hello"
        self.assertEqual(self.adapter._build_payload(GenerationRequest(prompt=raw))["input"], raw)

    def test_provider_reference_mode_and_strength_from_existing_entry(self):
        parser = object.__new__(ConfigManager)
        provider = {
            "__template_key": "novelai", "name": "NAI", "base_url": "https://nai.invalid",
            "api_keys": ["x"], "available_models": ["nai-diffusion-5-full"],
            "reference_mode": "img2img", "img2img_strength": 0.2,
        }
        image = ImageData(data=_png(), mime_type="image/png")
        posted = []
        class Response:
            status = 200
            class content:
                @staticmethod
                async def iter_chunked(size):
                    yield image.data
        class Context:
            async def __aenter__(self): return Response()
            async def __aexit__(self, *args): return False
        class Session:
            def post(self, url, **kwargs):
                posted.append(kwargs["json"])
                return Context()
        for strength in (0.2, 0.8):
            provider["img2img_strength"] = strength
            cfg = parser._parse_provider_config(provider, {})
            generator = ImageGenerator(cfg)
            adapter = generator.adapter
            adapter._get_session = lambda: Session()
            # The existing upper-level entry point creates this request
            # without a per-request reference mode.
            req = GenerationRequest(prompt="forest", images=[image], resolution="1024×1024")
            result = asyncio.run(generator.generate_preconverted(req, images=[image]))
            self.assertEqual(result.images, [image.data])
            payload = posted[-1]
            self.assertEqual(payload["action"], "img2img")
            self.assertEqual(payload["parameters"]["strength"], strength)
            self.assertEqual(payload["parameters"]["img2img"]["strength"], strength)
            self.assertNotIn("director_reference_images", payload["parameters"])
            self.assertEqual(adapter._build_payload(GenerationRequest(prompt="forest"))["action"], "generate")
            with self.assertRaisesRegex(ValueError, "仅允许一张"):
                adapter._build_payload(GenerationRequest(prompt="forest", images=[image, image]))
            req.reference_mode = "nai_precise"
            payload = adapter._build_payload(req)
            self.assertEqual(payload["action"], "generate")
            self.assertNotIn("strength", payload["parameters"])
            self.assertEqual(payload["parameters"]["director_reference_strength_values"], [1.5])
        self.assertEqual(len(posted), 2)
        cfg.extra["img2img_strength"] = float("nan")
        self.assertEqual(adapter._img2img_strength(), 0.55)

    def test_http_and_zip_limits(self):
        from astrbot_plugin_image_generation.adapter import novelai_adapter as module
        async def chunks(size):
            yield b"abc"
            yield b"def"
        response = SimpleNamespace(content=SimpleNamespace(iter_chunked=chunks))
        self.assertEqual(asyncio.run(self.adapter._read_limited_response(response)), b"abcdef")
        with patch.object(module, "NAI_MAX_RESPONSE_BYTES", 5):
            with self.assertRaisesRegex(ValueError, "大小限制"):
                asyncio.run(self.adapter._read_limited_response(response))
        good = _png((32, 32))
        self.assertEqual(self.adapter._extract_png_images(good), [good])
        self.assertEqual(self.adapter._extract_png_images(module.PNG_SIGNATURE+b"broken"), [])
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("large.png", b"x"*200000)
            z.writestr("metadata.txt", b"x"*200000)
            z.writestr("valid.png", good)
        with patch.object(module, "NAI_MAX_PNG_BYTES", 10000):
            self.assertEqual(self.adapter._extract_png_images(archive.getvalue()), [good])
        with patch.object(module, "NAI_MAX_RESPONSE_BYTES", 1):
            self.assertEqual(self.adapter._extract_png_images(archive.getvalue()), [])
        # Ensure aggregate uncompressed PNG data is bounded even when the ZIP
        # itself remains below the cap, with each file independently valid.
        buf = io.BytesIO()
        big = _png((512, 512))
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("1.png", big)
            z.writestr("2.png", big)
        self.assertLess(len(buf.getvalue()), len(big) + 20)
        with patch.object(module, "NAI_MAX_RESPONSE_BYTES", len(big) + 20):
            self.assertEqual(self.adapter._extract_png_images(buf.getvalue()), [big])

    def test_precise_payload_five_arrays_and_outfit_strength(self):
        images = [
            ImageData(data=_png((300, 200)), mime_type="image/png"),
            ImageData(data=_png((200, 300)), mime_type="image/png"),
        ]
        payload = self.adapter._build_payload(
            GenerationRequest(
                prompt="raw prompt",
                negative_prompt="raw negative",
                images=images,
                reference_mode="nai_precise",
                outfit_reference_count=1,
                outfit_reference_strength=1.2,
                resolution="1024×1024",
            )
        )
        params = payload["parameters"]
        n = len(images)
        for key in (
            "director_reference_images",
            "director_reference_descriptions",
            "director_reference_strength_values",
            "director_reference_secondary_strength_values",
            "director_reference_information_extracted",
        ):
            self.assertEqual(len(params[key]), n, key)
        self.assertEqual(params["director_reference_strength_values"], [1.5, 1.2])
        self.assertEqual(params["director_reference_secondary_strength_values"], [0.0, 0.0])
        self.assertEqual(params["director_reference_information_extracted"], [1.0, 1.0])
        self.assertEqual(
            [
                d["caption"]["base_caption"]
                for d in params["director_reference_descriptions"]
            ],
            ["character", "costume"],
        )
        self.assertIs(params["qualityToggle"], False)
        for encoded in params["director_reference_images"]:
            import base64

            with Image.open(io.BytesIO(base64.b64decode(encoded))) as img:
                self.assertIn(img.size, set(NAI_V5_REFERENCE_BUCKETS))

    def test_precise_rejects_too_many_and_bad_outfit_count(self):
        img = ImageData(data=_png(), mime_type="image/png")
        with self.assertRaises(ValueError) as ctx:
            self.adapter._build_payload(
                GenerationRequest(
                    prompt="p",
                    images=[img] * (NAI_V5_MAX_REFERENCES + 1),
                    reference_mode="nai_precise",
                    resolution="1024×1024",
                )
            )
        self.assertIn("最多支持", str(ctx.exception))
        with self.assertRaises(ValueError):
            self.adapter._build_payload(
                GenerationRequest(
                    prompt="p",
                    images=[img],
                    reference_mode="nai_precise",
                    outfit_reference_count=2,
                    resolution="1024×1024",
                )
            )

    def test_img2img_payload_and_outfit_conflict(self):
        source = ImageData(data=_png((1024, 1536)), mime_type="image/png")
        payload = self.adapter._build_payload(
            GenerationRequest(
                prompt="p",
                negative_prompt="n",
                images=[source],
                reference_mode="nai_img2img",
                resolution="768×512",
            )
        )
        self.assertEqual(payload["action"], "img2img")
        params = payload["parameters"]
        self.assertIs(params["qualityToggle"], False)
        self.assertNotIn("director_reference_images", params)
        import base64

        with Image.open(io.BytesIO(base64.b64decode(params["image"]))) as out:
            self.assertEqual(out.size, (768, 512))
        with self.assertRaises(ValueError):
            self.adapter._build_payload(
                GenerationRequest(
                    prompt="p",
                    images=[source],
                    reference_mode="nai_img2img",
                    outfit_reference_count=1,
                    resolution="768×512",
                )
            )

    def test_nai_retry_is_one_paid_attempt(self):
        calls = []
        original = self.adapter._generate_once

        async def fake_once(request):
            calls.append(1)
            return GenerationResult(images=None, error="API 错误 (504): gateway timeout")

        self.adapter._generate_once = fake_once
        result = asyncio.run(
            self.adapter.generate(
                GenerationRequest(
                    prompt="p",
                    negative_prompt="n",
                    resolution="1024×1024",
                    task_id="retry-test",
                )
            )
        )
        self.assertFalse(result.images)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.cfg.max_retry_attempts, 3)  # direct config value stays explicit
        self.assertFalse(self.adapter._is_retryable_error("timeout"))
        self.adapter._generate_once = original

    def test_provider_parser_nai_never_inherits_global_retry(self):
        parser = object.__new__(ConfigManager)
        base = {
            "__template_key": "novelai",
            "name": "novelai",
            "base_url": "https://nai.invalid/ai/generate-image",
            "api_keys": ["x"],
            "available_models": ["nai-diffusion-5-full"],
            "capability_options": ["文生图"],
        }
        for explicit in (None, 0, 1, 3):
            item = dict(base)
            if explicit is not None:
                item["max_retry_attempts"] = explicit
            cfg = parser._parse_provider_config(item, {"max_retry_attempts": 3})
            self.assertEqual(cfg.max_retry_attempts, 1, explicit)

    def test_actual_generate_http_posts_the_validated_payload(self):
        posted = []
        png = _png((320, 240))

        class Response:
            status = 200

            class content:
                @staticmethod
                async def iter_chunked(size):
                    yield png

        class PostContext:
            async def __aenter__(self):
                return Response()

            async def __aexit__(self, *args):
                return False

        class Session:
            def post(self, url, **kwargs):
                posted.append({"url": url, **kwargs})
                return PostContext()

        self.adapter._get_session = lambda: Session()
        request = GenerationRequest(
            prompt="raw prompt",
            negative_prompt="raw negative",
            images=[ImageData(data=_png((300, 300)), mime_type="image/png")],
            reference_mode="nai_precise",
            resolution="1024×1024",
            task_id="adapter-http-test",
        )
        from astrbot_plugin_image_generation.adapter import (
            novelai_adapter as nai_adapter_module,
        )

        with patch.object(nai_adapter_module.logger, "info") as log_info:
            result = asyncio.run(self.adapter.generate(request))
        self.assertFalse(result.error)
        self.assertEqual(result.images, [png])
        self.assertEqual(len(posted), 1)
        params = posted[0]["json"]["parameters"]
        self.assertEqual(
            len(params["director_reference_secondary_strength_values"]), 1
        )
        self.assertEqual(
            len(params["director_reference_information_extracted"]), 1
        )
        self.assertIs(params["qualityToggle"], False)
        messages = [
            str(call.args[0]) for call in log_info.call_args_list if call.args
        ]
        self.assertTrue(any("character×1" in message for message in messages))
        self.assertFalse(any("character&style" in message for message in messages))

    def test_request_positional_signature_is_preserved(self):
        images = [ImageData(data=_png(), mime_type="image/png")]
        request = GenerationRequest("landscape", images, "1:1", "1024×1024")
        self.assertEqual(request.images, images)
        self.assertEqual(request.aspect_ratio, "1:1")
        self.assertEqual(request.resolution, "1024×1024")

    def test_unconfigured_endpoint_returns_error_without_network(self):
        self.adapter.base_url = ""
        result = self.adapter._pre_generate(GenerationRequest(prompt="p"))
        self.assertIsNotNone(result)
        self.assertIn("接口地址", result.error)
        self.adapter._get_session = Mock(side_effect=AssertionError("no request allowed"))
        result = asyncio.run(self.adapter._generate_once(GenerationRequest(prompt="p")))
        self.assertIn("接口地址", result.error)
        self.adapter._get_session.assert_not_called()


class AdapterFallbackGuardTests(unittest.IsolatedAsyncioTestCase):
    async def test_novelai_primary_never_falls_back_after_error(self):
        cfg = SimpleNamespace(type=AdapterType.NOVELAI, name="nai", model="nai-diffusion-5-full")
        gen = SimpleNamespace(adapter_config=cfg)
        failed = GenerationResult(error="timeout")
        ex = SimpleNamespace(generator_pool=object(), _run_generator_request=AsyncMock(return_value=failed),
                             config_manager=SimpleNamespace(resolve_failover_candidates=Mock()))
        result, key = await GenerationExecutor._generate_one_image_request(
            ex, GenerationRequest(prompt="p"), generator=gen)
        self.assertIs(result, failed)
        ex._run_generator_request.assert_awaited_once()
        ex.config_manager.resolve_failover_candidates.assert_not_called()
