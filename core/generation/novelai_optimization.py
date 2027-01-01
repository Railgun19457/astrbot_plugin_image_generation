"""Bridge the public V5 optimizer to a resolved V2 provider/task."""

from __future__ import annotations

import asyncio
import re

from ..shared.nai_artist_pool import load_catalog, make_artist_plan
from ..shared.nai_clean_context import build_reference_metadata
from ..shared.nai_v5_tokenizer import NAI_V5_FULL_TOKEN_LIMIT, get_nai_v5_token_counter
from .nai_prompt_cleaner import NAIPromptCleaner, NAIPromptCleanResult


async def optimize_novelai_task(
    record, generator, images, *, recent=None, artist_catalog=None
) -> NAIPromptCleanResult:
    # Sample and validate against a single immutable task-local catalog snapshot.
    catalog = load_catalog() if artist_catalog is None else artist_catalog
    extra = generator.adapter_config.extra
    request = record.primary
    width, height = map(int, request.native_size.split("x"))
    cleaner = NAIPromptCleaner(
        {
            "enabled": True,
            "base_url": extra.get("prompt_optimizer_base_url"),
            "model": extra.get("prompt_optimizer_model"),
            "api_key": extra.get("prompt_optimizer_api_key"),
            "max_tokens": extra.get("prompt_optimizer_max_tokens", 8192),
            "timeout": extra.get("prompt_optimizer_timeout", 180),
            "response_format": "json_object"
            if extra.get("prompt_optimizer_json_mode", True)
            else "text",
            "reasoning_effort": extra.get("prompt_optimizer_reasoning_effort", ""),
        }
    )
    result = await cleaner.clean(
        record.prompt,
        negative=request.negative_prompt or "",
        # The upstream adapter already appends selected quality tags.
        quality_preset="none",
        references=build_reference_metadata(
            image_count=len(images),
            reference_mode="nai_img2img"
            if extra.get("reference_mode") == "img2img"
            else "nai_precise",
            outfit_reference_count=request.parameters.get(
                "extra_novelai_outfit_count", 0
            ),
            outfit_reference_strength=request.parameters.get(
                "extra_novelai_outfit_strength", 1
            ),
            img2img_strength=extra.get("img2img_strength", 0.55),
        ),
        target_canvas={"width": width, "height": height},
        artist_plan=make_artist_plan(
            explicit_prompt=record.prompt, recent=recent, catalog=catalog
        ),
        artist_catalog=catalog,
    )
    if result is None:
        return NAIPromptCleanResult(error="优化器已启用但未返回有效结果")
    if result.error:
        return result
    literal = re.search(r"(?i)(?<![\w])text\s*:", record.prompt)
    if literal and not result.positive.endswith(record.prompt[literal.start() :]):
        return NAIPromptCleanResult(error="优化器未原样保留指定的 Text: 文本")
    if record.negative_prompt == "":
        result.negative = ""  # V2 explicitly clears a request-level negative.
    # Validate the actual payload after the adapter adds its own quality preset.
    final = generator.adapter._quality_prompt(result.positive)
    count = await asyncio.to_thread(get_nai_v5_token_counter().count, final)
    if count > NAI_V5_FULL_TOKEN_LIMIT:
        return NAIPromptCleanResult(error="应用画质预设后提示词超出 V5 token 预算")
    return result
