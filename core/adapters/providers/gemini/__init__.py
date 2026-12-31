from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import GeminiAdapter

    return GeminiAdapter(config)


definition = AdapterDefinition(
    AdapterType.GEMINI,
    __file__,
    create,
)
