from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import SiliconFlowAdapter

    return SiliconFlowAdapter(config)


definition = AdapterDefinition(
    AdapterType.SILICONFLOW,
    __file__,
    create,
    describe=lambda config, model: {"edit": True} if "edit" in model.lower() else {},
)
