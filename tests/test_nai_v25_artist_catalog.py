"""Public-only artist library regressions; no model or network requests."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from astrbot_plugin_image_generation.core.generation.executor import GenerationExecutor
from astrbot_plugin_image_generation.core.generation.nai_prompt_cleaner import (
    NAIPromptCleaner,
)
from astrbot_plugin_image_generation.core.page.api import ImageGenerationPageAPI
from astrbot_plugin_image_generation.core.shared.nai_artist_pool import (
    CATEGORY_IDS,
    make_artist_plan,
    validate_artist_plan,
)
from astrbot_plugin_image_generation.core.shared.nai_artist_store import (
    ArtistCatalogStore,
    CatalogConflict,
)
from test_nai_v25_optimizer import api_response, generator, record


def all_tags():
    return {code: [] for code in CATEGORY_IDS}


class CatalogStoreTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = ArtistCatalogStore(Path(self.directory.name))

    def test_bundled_fallback_and_persistent_new_instance(self):
        initial = self.store.read()
        self.assertFalse(self.store.path.exists())
        self.assertTrue(
            all(not group["tags"] for group in initial["categories"].values())
        )
        tags = all_tags()
        tags["A"] = ["artist:fixture alpha (example)"]
        tags["B"] = tags["A"].copy()  # Valid across categories.
        updated = self.store.save(initial["revision"], tags)
        self.assertNotEqual(initial["revision"], updated["revision"])
        self.assertEqual(ArtistCatalogStore(Path(self.directory.name)).read(), updated)
        self.assertEqual(
            updated["categories"]["A"]["label"], initial["categories"]["A"]["label"]
        )
        self.assertEqual(updated["categories"]["A"]["tags"], tags["A"])

    def test_conflict_and_invalid_inputs_preserve_exact_bytes(self):
        initial = self.store.read()
        tags = all_tags()
        tags["A"] = ["artist:fixture alpha"]
        saved = self.store.save(initial["revision"], tags)
        content = self.store.path.read_bytes()
        with self.assertRaises(CatalogConflict):
            self.store.save(initial["revision"], all_tags())
        for bad in [
            ["artist:fixture alpha", "artist:FIXTURE alpha"],
            ["artist:alpha, cat"],
            ["1.2::artist:alpha::"],
            ["artist:alpha\nartist:beta"],
            ["artist:a" + "b" * 200],
            ["artist:alpha\x00"],
            "artist:alpha",
            [f"artist:fixture {i}" for i in range(501)],
        ]:
            data = all_tags()
            data["A"] = bad
            with self.subTest():
                with self.assertRaises(ValueError):
                    self.store.save(saved["revision"], data)
                self.assertEqual(self.store.path.read_bytes(), content)
        with self.assertRaises(ValueError):
            self.store.save(saved["revision"], {"../other": ["artist:x"]})
        self.assertEqual(self.store.path.read_bytes(), content)

    def test_atomic_write_failure_does_not_replace_saved_catalog(self):
        revision = self.store.read()["revision"]
        first = self.store.save(revision, all_tags())
        before = self.store.path.read_bytes()
        new_tags = all_tags()
        new_tags["A"] = ["artist:fixture alpha"]
        with (
            patch(
                "astrbot_plugin_image_generation.core.shared.atomic.os.replace",
                side_effect=OSError("fixture"),
            ),
            self.assertRaises(OSError),
        ):
            self.store.save(first["revision"], new_tags)
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(list(Path(self.directory.name).iterdir()), [self.store.path])

    def test_corrupt_override_does_not_silently_reset(self):
        self.store.path.write_text("corrupt", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.store.read()
        self.assertEqual(self.store.path.read_text(), "corrupt")

    def test_old_plan_uses_same_snapshot_after_update(self):
        initial = self.store.read()
        tags = all_tags()
        tags["B"] = ["artist:fixture alpha"]
        saved = self.store.save(initial["revision"], tags)
        original = self.store.snapshot()
        plan = make_artist_plan(catalog=original)
        current = self.store.save(saved["revision"], all_tags())
        self.assertEqual(validate_artist_plan(plan, catalog=original), plan)
        self.assertEqual(
            plan["candidates"], [{"tag": "artist:fixture alpha", "category": "B"}]
        )
        with self.assertRaises(ValueError):
            validate_artist_plan(plan, catalog=current["categories"])


class CatalogIntegrationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = ArtistCatalogStore(Path(self.directory.name))
        self.plugin = SimpleNamespace(artist_catalog=self.store, context=Mock())
        self.page = ImageGenerationPageAPI(self.plugin)

    async def test_public_page_bridge_read_save_conflict_and_bad_request(self):
        self.page.register()
        routes = {
            call.args[0]: (call.args[1], call.args[2])
            for call in self.plugin.context.register_web_api.call_args_list
        }
        get, methods = routes[
            "/astrbot_plugin_image_generation/page/nai/artist-catalog"
        ]
        self.assertEqual(methods, ["GET"])
        save, methods = routes[
            "/astrbot_plugin_image_generation/page/nai/artist-catalog/save"
        ]
        self.assertEqual(methods, ["POST"])
        mod = "astrbot_plugin_image_generation.core.page.api"
        with (
            patch(f"{mod}.json_response", side_effect=lambda data: data),
            patch(
                f"{mod}.error_response",
                side_effect=lambda message, status_code: (message, status_code),
            ),
            patch(f"{mod}.request", new=SimpleNamespace(json=AsyncMock())) as req,
        ):
            read = req.json
            initial = await get()
            tags = all_tags()
            tags["A"] = ["artist:fixture alpha"]
            read.return_value = {"revision": initial["revision"], "tags": tags}
            saved = await save()
            self.assertEqual((await get()), saved)
            self.assertEqual((await save())[1], 409)
            read.return_value = []
            self.assertEqual((await save())[1], 400)

    async def test_public_task_uses_store_catalog_and_http_is_mocked(self):
        tags = all_tags()
        tags["B"] = ["artist:fixture alpha"]
        self.store.save(self.store.read()["revision"], tags)
        harness = SimpleNamespace(
            artist_catalog=self.store,
            task_manager=Mock(),
            safety_auditor=SimpleNamespace(
                audit_prompt=AsyncMock(return_value=(True, ""))
            ),
            settle_generation_task_quota_once=Mock(),
        )
        harness.task_manager.list_generation_tasks.return_value = []
        r = record()
        with patch.object(
            NAIPromptCleaner,
            "_post_chat",
            new_callable=AsyncMock,
            return_value=(api_response("cat, artist:fixture alpha"), None, 0.1),
        ) as send:
            self.assertTrue(
                await GenerationExecutor._prepare_novelai_prompt(
                    harness, r, generator(), []
                )
            )
        self.assertEqual(r.optimized_prompt, "cat, artist:fixture alpha")
        body = send.await_args.args[2]
        payload = json.loads(body["messages"][1]["content"])
        self.assertEqual(
            payload["artist_plan"]["candidates"],
            [{"tag": "artist:fixture alpha", "category": "B"}],
        )
        self.assertNotIn("fake-image-key", json.dumps(body))
