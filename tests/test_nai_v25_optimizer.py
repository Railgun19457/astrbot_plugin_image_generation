"""Offline regressions against the V2 schema and real NAI request construction.

Run in AstrBot 4.30.5 with the plugin requirements installed. No live API calls.
"""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from astrbot_plugin_image_generation.core.adapters.providers.novelai.adapter import (
    NovelAIAdapter,
)
from astrbot_plugin_image_generation.core.adapters.registry import REGISTRY
from astrbot_plugin_image_generation.core.generation.executor import GenerationExecutor
from astrbot_plugin_image_generation.core.generation.nai_prompt_cleaner import (
    NAIPromptCleaner,
    NAIPromptCleanResult,
)
from astrbot_plugin_image_generation.core.generation.novelai_optimization import (
    optimize_novelai_task,
)
from astrbot_plugin_image_generation.core.page.secrets import mask, restore
from astrbot_plugin_image_generation.core.schema.compiler import active_values
from astrbot_plugin_image_generation.core.shared.nai_artist_pool import (
    load_catalog,
    validate_prompt_emphasis,
)
from astrbot_plugin_image_generation.core.shared.nai_v5_tokenizer import (
    get_nai_v5_token_counter,
)
from astrbot_plugin_image_generation.core.shared.types import (
    AdapterConfig,
    AdapterRequest,
    AdapterType,
    ResolvedRequest,
)
from astrbot_plugin_image_generation.core.tasks.history import TaskHistoryMixin
from astrbot_plugin_image_generation.core.tasks.models import GenerationTask
from astrbot_plugin_image_generation.core.tasks.store import GenerationTaskStore


def api_response(positive="cat, 1.2::blue sky::", negative="lowres", finish="stop"):
    return json.dumps(
        {
            "choices": [
                {
                    "finish_reason": finish,
                    "message": {
                        "content": json.dumps(
                            {"positive": positive, "negative": negative, "warnings": []}
                        ),
                    },
                }
            ]
        }
    )


def record(**kwargs):
    return GenerationTask(
        task_id="fixture",
        source="指令",
        unified_msg_origin="test",
        prompt_summary="cat",
        prompt="cat under blue sky",
        reference_image_count=0,
        requested_count=3,
        aspect_ratio="2:3",
        resolution="",
        model="test/nai-diffusion-5-full",
        primary=ResolvedRequest(
            "832x1216", "bad anatomy", {"steps": 28, "cfg_scale": 6}
        ),
        **kwargs,
    )


def generator(*, enabled=True, preset="standard", **extra):
    cfg = AdapterConfig(
        type=AdapterType.NOVELAI,
        name="test",
        base_url="https://example.invalid",
        api_keys=["fake-image-key"],
        model="nai-diffusion-5-full",
        extra={
            "prompt_optimizer_enabled": enabled,
            "prompt_optimizer_api_key": "fake-text-key",
            "prompt_optimizer_base_url": "https://text.example.invalid/v1",
            "prompt_optimizer_model": "fixture-model",
            "quality_preset": preset,
            **extra,
        },
    )
    return SimpleNamespace(adapter_config=cfg, adapter=NovelAIAdapter(cfg))


class SchemaTests(unittest.TestCase):
    def test_all_adapters_compile_and_nai_policy_still_disabled(self):
        self.assertEqual(len(REGISTRY), len(AdapterType))
        for d in REGISTRY.values():
            self.assertTrue(d.schema["items"])
        policy = REGISTRY[AdapterType.NOVELAI].policy
        self.assertFalse(
            policy.retry
            or policy.cross_channel
            or policy.fallback
            or policy.target
            or policy.resume
        )

    def test_default_disabled(self):
        fields = REGISTRY[AdapterType.NOVELAI].schema["items"]
        values = active_values(fields, {})
        self.assertIs(values["prompt_optimizer_enabled"], False)
        self.assertNotIn("prompt_optimizer_api_key", values)

    def test_secret_mask_and_endpoint_change(self):
        provider = {
            "id": "p",
            "type": "novelai",
            "config": {
                "prompt_optimizer_api_key": "fake-text-key",
                "prompt_optimizer_base_url": "https://example.invalid",
                "api_keys": ["fake-img-key"],
            },
        }
        import copy

        original = {"providers": [provider]}
        masked = mask(copy.deepcopy(original))
        config = masked["providers"][0]["config"]
        self.assertNotIn("fake-text-key", str(masked))
        self.assertEqual(restore(masked, original), None)
        self.assertEqual(config["prompt_optimizer_api_key"], "fake-text-key")
        changed = mask(copy.deepcopy(original))
        changed["providers"][0]["config"]["prompt_optimizer_base_url"] = (
            "https://other.invalid"
        )
        with self.assertRaises(ValueError):
            restore(changed, original)

    def test_public_catalog_empty_and_syntax(self):
        self.assertTrue(all(not v["tags"] for v in load_catalog().values()))
        self.assertIsNone(validate_prompt_emphasis("cat, 1.2::blue sky::"))
        self.assertIsNotNone(validate_prompt_emphasis("cat, 1.2::blue sky"))

    def test_tokenizer_is_real(self):
        t = get_nai_v5_token_counter()
        self.assertGreater(t.count("cat"), 0)
        self.assertGreater(t.count("cat, " * 3000), 1471)

    def test_task_store_roundtrip(self):
        r = record()
        r.optimized_prompt = "cat, blue sky"
        r.prompt_optimization_status = "optimized"
        with tempfile.TemporaryDirectory() as d:
            s = GenerationTaskStore(Path(d) / "tasks.json")
            s.save([r])
            actual = s.load()[0]
            self.assertEqual(actual.prompt, r.prompt)
            self.assertEqual(actual.optimized_prompt, r.optimized_prompt)
            self.assertEqual(actual.prompt_optimization_status, "optimized")

    def test_history_disabled_quota_journal_drops_optimized_prompt(self):
        r = record()
        r.optimized_prompt = "fixture-private-optimized-text"
        r.prompt_optimization_status = "optimized"
        h = SimpleNamespace(
            _generation_tasks={"fixture": r},
            _enable_generation_task_history=False,
            _resume_tasks_on_reload=False,
            _needs_quota_recovery=lambda _: True,
            _quota_recovery_store=Mock(),
        )
        TaskHistoryMixin._save_generation_tasks(h, r)
        recovered = h._quota_recovery_store.save.call_args.args[0][0]
        self.assertEqual(recovered.optimized_prompt, "")
        self.assertEqual(recovered.prompt_optimization_status, "")
        self.assertEqual(r.optimized_prompt, "fixture-private-optimized-text")

    def test_quality_presets_and_actual_payload(self):
        for preset, expected in [
            ("none", "cat"),
            ("standard", "cat, very aesthetic, masterpiece, no text"),
            ("light", "cat, very aesthetic, amazing quality, no text"),
        ]:
            with self.subTest(preset=preset):
                g = generator(enabled=False, preset=preset)
                p = g.adapter._build_payload(
                    AdapterRequest(
                        prompt="cat", native_size="832x1216", negative_prompt="lowres"
                    )
                )
                self.assertEqual(p["input"], expected)
                self.assertEqual(p["parameters"]["negative_prompt"], "lowres")
                self.assertFalse(p["parameters"]["qualityToggle"])


class OptimizationTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_optimizer_payload_valid(self):
        g = generator()
        r = record()
        # Deliberately pass opaque fixture bytes; never sent to text model.
        images = [SimpleNamespace(data=b"private-fake-binary")]
        with patch.object(
            NAIPromptCleaner,
            "_post_chat",
            new_callable=AsyncMock,
            return_value=(api_response(), None, 0.1),
        ) as send:
            result = await optimize_novelai_task(r, g, images)
            self.assertTrue(result.ok, result.error)
            self.assertEqual(send.await_count, 1)
            args = send.await_args.args
            self.assertEqual(
                args[0], "https://text.example.invalid/v1/chat/completions"
            )
            self.assertEqual(args[1], "fake-text-key")
            body = args[2]
            payload = json.loads(body["messages"][1]["content"])
            self.assertEqual(payload["positive"], r.prompt)
            self.assertEqual(payload["negative"], "bad anatomy")
            self.assertEqual(payload["quality_preset"], "none")
            self.assertEqual(payload["target_canvas"]["orientation"], "portrait")
            self.assertEqual(payload["target_canvas"]["aspect_ratio"], "13:19")
            self.assertEqual(payload["references"][0]["type"], "character")
            self.assertNotIn("private-fake-binary", json.dumps(body))
            self.assertNotIn("fake-image-key", json.dumps(body))
            self.assertNotIn("fake-text-key", json.dumps(body))

    async def test_bounded_validation_retry_and_timeout(self):
        g = generator()
        r = record()
        with patch.object(
            NAIPromptCleaner,
            "_post_chat",
            new_callable=AsyncMock,
            side_effect=[
                (api_response("cat, 1.2::blue sky"), None, 0.1),
                (api_response(), None, 0.1),
            ],
        ) as send:
            result = await optimize_novelai_task(r, g, [])
            self.assertTrue(result.ok, result.error)
            self.assertEqual(send.await_count, 2)
        with patch.object(
            NAIPromptCleaner,
            "_post_chat",
            new_callable=AsyncMock,
            return_value=(None, "timeout", 0.1),
        ) as send:
            result = await optimize_novelai_task(r, g, [])
            self.assertFalse(result.ok)
            self.assertEqual(send.await_count, 1)

    async def test_literal_text_and_negative_clear(self):
        g = generator()
        r = record(negative_prompt="")
        r.prompt = "cat, Text: hello world"
        with patch.object(
            NAIPromptCleaner,
            "_post_chat",
            new_callable=AsyncMock,
            return_value=(api_response("cat, Text: hello world"), None, 0.1),
        ):
            result = await optimize_novelai_task(r, g, [])
            self.assertTrue(result.ok, result.error)
            self.assertEqual(result.negative, "")
        with patch.object(
            NAIPromptCleaner,
            "_post_chat",
            new_callable=AsyncMock,
            return_value=(api_response("cat, Text: goodbye"), None, 0.1),
        ):
            self.assertFalse((await optimize_novelai_task(r, g, [])).ok)

    async def test_executor_once_before_each_image_batch(self):
        r = record()
        g = generator()
        harness = SimpleNamespace(
            task_manager=Mock(),
            safety_auditor=SimpleNamespace(
                audit_prompt=AsyncMock(return_value=(True, ""))
            ),
            settle_generation_task_quota_once=Mock(),
        )
        harness.task_manager.list_generation_tasks.return_value = []
        with patch(
            "astrbot_plugin_image_generation.core.generation.novelai_optimization.optimize_novelai_task",
            new_callable=AsyncMock,
            return_value=NAIPromptCleanResult(positive="cat, sky", negative="lowres"),
        ) as optimize:
            self.assertTrue(
                await GenerationExecutor._prepare_novelai_prompt(harness, r, g, [])
            )
            self.assertTrue(
                await GenerationExecutor._prepare_novelai_prompt(harness, r, g, [])
            )
            self.assertEqual(optimize.await_count, 1)
            self.assertEqual(r.prompt, "cat under blue sky")
            self.assertEqual(r.optimized_prompt, "cat, sky")
            self.assertEqual(r.primary.negative_prompt, "lowres")
            self.assertEqual(r.prompt_optimization_status, "optimized")
            self.assertEqual(harness.safety_auditor.audit_prompt.await_count, 1)
            self.assertEqual(harness.task_manager.checkpoint_remote.call_count, 2)

    async def test_executor_disabled_other_provider_and_failure(self):
        r = record()
        h = SimpleNamespace(
            task_manager=Mock(),
            safety_auditor=SimpleNamespace(
                audit_prompt=AsyncMock(return_value=(False, "blocked"))
            ),
            settle_generation_task_quota_once=Mock(),
        )
        h.task_manager.list_generation_tasks.return_value = []
        with patch(
            "astrbot_plugin_image_generation.core.generation.novelai_optimization.optimize_novelai_task",
            new_callable=AsyncMock,
            return_value=NAIPromptCleanResult(positive="cat", negative="lowres"),
        ) as optimize:
            self.assertTrue(
                await GenerationExecutor._prepare_novelai_prompt(
                    h, r, generator(enabled=False), []
                )
            )
            self.assertTrue(
                await GenerationExecutor._prepare_novelai_prompt(
                    h,
                    r,
                    SimpleNamespace(
                        adapter_config=AdapterConfig(type=AdapterType.OPENAI)
                    ),
                    [],
                )
            )
            self.assertEqual(optimize.await_count, 0)
            self.assertFalse(
                await GenerationExecutor._prepare_novelai_prompt(h, r, generator(), [])
            )
            self.assertEqual(r.prompt_optimization_status, "failed")
            h.task_manager.mark_generation_task_failed.assert_called_once()
            self.assertEqual(
                h.task_manager.mark_generation_task_failed.call_args.kwargs[
                    "billing_status"
                ],
                "none",
            )

    async def test_executor_does_not_dispatch_image_when_optimization_fails(self):
        r = record()
        g = generator()
        g.convert_reference_images = AsyncMock()
        harness = SimpleNamespace(
            _prepare_novelai_prompt=AsyncMock(return_value=False),
            _generate_image_requests_concurrently=AsyncMock(),
        )
        await GenerationExecutor._do_generate_and_send(harness, r, g, [], "2:3", None)
        g.convert_reference_images.assert_not_awaited()
        harness._generate_image_requests_concurrently.assert_not_awaited()

    async def test_failed_or_uncertain_optimizer_does_not_repeat(self):
        r = record()
        h = SimpleNamespace(
            task_manager=Mock(), settle_generation_task_quota_once=Mock()
        )
        r.prompt_optimization_status = "optimizing"
        with patch(
            "astrbot_plugin_image_generation.core.generation.novelai_optimization.optimize_novelai_task",
            new_callable=AsyncMock,
        ) as optimize:
            self.assertFalse(
                await GenerationExecutor._prepare_novelai_prompt(h, r, generator(), [])
            )
            self.assertEqual(optimize.await_count, 0)

    async def test_token_budget_never_truncates_and_retries_at_most_once(self):
        r = record()
        with patch.object(
            NAIPromptCleaner,
            "_post_chat",
            new_callable=AsyncMock,
            return_value=(api_response("cat, " * 2000), None, 0.1),
        ) as send:
            result = await optimize_novelai_task(r, generator(), [])
            self.assertFalse(result.ok)
            self.assertEqual(send.await_count, 2)

    async def test_missing_config_does_not_make_text_or_image_request(self):
        r = record()
        with patch.object(
            NAIPromptCleaner, "_post_chat", new_callable=AsyncMock
        ) as send:
            result = await optimize_novelai_task(
                r, generator(prompt_optimizer_api_key=""), []
            )
            self.assertFalse(result.ok)
            self.assertEqual(send.await_count, 0)

    async def test_actual_native_payload_after_optimizer(self):
        g = generator()
        r = record()
        with patch.object(
            NAIPromptCleaner,
            "_post_chat",
            new_callable=AsyncMock,
            return_value=(api_response(), None, 0.1),
        ):
            result = await optimize_novelai_task(r, g, [])
            self.assertTrue(result.ok)
        prepared = await g.adapter.prepare_request(
            AdapterRequest(
                prompt=result.positive,
                negative_prompt=result.negative,
                native_size=r.primary.native_size,
                parameters=r.primary.parameters,
            )
        )
        payload = prepared[2]
        self.assertEqual(
            payload["input"],
            "cat, 1.2::blue sky::, very aesthetic, masterpiece, no text",
        )
        self.assertEqual(payload["parameters"]["negative_prompt"], "lowres")
        self.assertEqual(payload["parameters"]["width"], 832)
        self.assertEqual(payload["parameters"]["height"], 1216)
        self.assertEqual(payload["parameters"]["steps"], 28)

    def test_truncated_response(self):
        self.assertIsNone(
            NAIPromptCleaner.parse_response(api_response(finish="length"))
        )


if __name__ == "__main__":
    unittest.main()
