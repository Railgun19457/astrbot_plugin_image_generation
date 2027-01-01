from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import ModelScopeAdapter

    return ModelScopeAdapter(config)


definition = AdapterDefinition(
    AdapterType.MODELSCOPE,
    __file__,
    create,
    describe=lambda config, model: {"edit": True} if "edit" in model.lower() else {},
)
