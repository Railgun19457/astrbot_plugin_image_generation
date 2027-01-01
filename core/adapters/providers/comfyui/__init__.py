from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import ComfyUIAdapter

    return ComfyUIAdapter(config)


definition = AdapterDefinition(
    AdapterType.COMFYUI,
    __file__,
    create,
    requires_key=False,
    preserve_version_path=True,
)
