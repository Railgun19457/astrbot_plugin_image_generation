from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import CodexOAuthAdapter

    return CodexOAuthAdapter(config, oauth_store=oauth_store)


definition = AdapterDefinition(
    AdapterType.CODEX_OAUTH,
    __file__,
    create,
    requires_key=False,
    describe=lambda config, model: {"edit": True},
    oauth=True,
)
