from astrbot_plugin_image_generation.core.config.profiles import profiles
from astrbot_plugin_image_generation.core.page.model_fetcher import map_discovery
from astrbot_plugin_image_generation.core.shared.types import AdapterConfig


def test_merge():
    fields = {
        "list_path": "items",
        "id_path": "key",
        "fields": {
            "gif": "supports.animation",
            "enabled": "online",
            "references": "refs",
            "aliases": "name",
        },
    }
    models = map_discovery(
        {
            "items": [
                {
                    "key": "a",
                    "supports": {"animation": True},
                    "online": True,
                    "refs": "required",
                    "name": "remote",
                }
            ]
        },
        fields,
    )
    provider = AdapterConfig(
        name="provider_a",
        available_models=["a"],
        extra={
            "model_cache": models,
            "model_profiles": {"a": {"gif": False, "aliases": ["local"]}},
        },
    )
    result = profiles([provider])["provider_a/a"]
    assert (
        result["aliases"] == ["local"] and not result["gif"] and result["min_refs"] == 1
    )
    assert "remote" not in str(result)
