from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import GrokAdapter

    return GrokAdapter(config)


definition = AdapterDefinition(
    AdapterType.GROK,
    __file__,
    create,
    describe=lambda config, model: {"edit": True},
)
