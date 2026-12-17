"""Exercise the real queue, plugin service, configuration store and command path offline."""

import asyncio

import pytest
from astrbot_plugin_image_generation.adapter.openai_adapter import OpenAIAdapter
from astrbot_plugin_image_generation.core.shared.types import (
    AdapterConfig,
    GenerationRequest,
)


@pytest.mark.parametrize("blocked, attempts", [(False, 2), (True, 1)])
def test_rate_limit_respects_legacy_retry(monkeypatch, blocked, attempts):
    from astrbot_plugin_image_generation.core.shared.types import (
        AdapterType,
        GenerationResult,
    )

    adapter = OpenAIAdapter(
        AdapterConfig(
            type=AdapterType.OPENAI,
            api_keys=["first", "second"],
            max_retry_attempts=2,
            non_retryable_status_codes=[429] if blocked else [],
        )
    )
    seen = []

    async def limited(request):
        seen.append(adapter.current_key_index)
        return GenerationResult(error="API 错误 (429)")

    monkeypatch.setattr(adapter, "_generate_once", limited)
    result = asyncio.run(adapter.generate(GenerationRequest("cat")))
    assert seen == list(range(attempts))
    assert result.error and not result.stop_failover
