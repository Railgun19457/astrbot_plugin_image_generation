from ....shared.types import AdapterType
from ...definition import AdapterDefinition


def create(config, *, oauth_store=None):
    from .adapter import VolcengineArkAdapter

    return VolcengineArkAdapter(config)


definition = AdapterDefinition(
    AdapterType.VOLCENGINE_ARK,
    __file__,
    create,
)
