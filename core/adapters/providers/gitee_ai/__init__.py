from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import GiteeAIAdapter

    return GiteeAIAdapter(config)


definition = AdapterDefinition(
    AdapterType.GITEE_AI,
    __file__,
    create,
)
