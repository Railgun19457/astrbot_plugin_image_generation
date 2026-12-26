from importlib import import_module

from astrbot_plugin_image_generation.core.adapters import providers


def test_adapter_compatibility():
    for name in providers.__all__:
        cls = getattr(providers, name)
        legacy = import_module(
            "astrbot_plugin_image_generation.adapter." + cls.__module__.split(".")[-1]
        )
        assert getattr(legacy, name) is cls
