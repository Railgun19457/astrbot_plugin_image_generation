from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import AgnesAIAdapter

    return AgnesAIAdapter(config)


definition = AdapterDefinition(
    AdapterType.AGNES_AI,
    __file__,
    create,
)
