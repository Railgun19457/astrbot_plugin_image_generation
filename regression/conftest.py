"""Exercise the real queue, plugin service, configuration store and command path offline."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from astrbot_plugin_image_generation import main
from astrbot_plugin_image_generation.core.config.store import default_page_settings


@pytest.fixture
def plugin(tmp_path, monkeypatch):
    monkeypatch.setattr(main.StarTools, "get_data_dir", lambda: tmp_path)
    monkeypatch.setattr(main, "get_astrbot_temp_path", lambda: str(tmp_path / "temp"))
    monkeypatch.setattr(main.ImageGenerationPageAPI, "register", lambda self: None)
    cfg = default_page_settings()
    cfg["api_providers"] = [
        {
            "__template_key": "custom_http",
            "name": "provider_a",
            "base_url": "https://api.example.com",
            "capability_options": ["文生图", "宽高比", "分辨率"],
            "available_models": ["first", "second"],
            "model_profiles": {
                "second": {
                    "aliases": ["动漫", "anime"],
                    "auto_select": True,
                    "shortcut_commands": ["动漫生图"],
                }
            },
        }
    ]
    cfg["generation"].update(model="provider_a/first", max_image_count=4)
    cfg["model_routing"]["auto_route"] = True
    cfg["user_limits"].update(
        rate_limit_seconds=0,
        enable_user_daily_limit=True,
        enable_group_daily_limit=True,
        user_daily_limit_count=3,
        group_daily_limit_count=4,
    )
    cfg["prompt_templates"]["preset_templates"] = [{"name": "夜景", "prompt": "柔光"}]
    cfg["prompt_templates"]["personas"] = [{"name": "看板娘", "prompt": "红色衣服"}]
    ctx = MagicMock()
    ctx.send_message = AsyncMock(return_value=True)
    return main.ImageGenerationPlugin(ctx, cfg)
