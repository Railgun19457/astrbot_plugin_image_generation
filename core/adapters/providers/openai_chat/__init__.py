from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import OpenAIChatAdapter

    return OpenAIChatAdapter(config)


definition = AdapterDefinition(
    AdapterType.OPENAI_CHAT,
    __file__,
    create,
)
