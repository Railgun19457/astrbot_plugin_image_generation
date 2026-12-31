from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import CodexResponsesAdapter

    return CodexResponsesAdapter(config)


definition = AdapterDefinition(
    AdapterType.CODEX_RESPONSES,
    __file__,
    create,
    describe=lambda config, model: {"edit": True},
    preserve_version_path=True,
)
