from ....shared.types import AdapterType
from ...definition import AdapterDefinition
from .settings import validate_config


def create(config, *, oauth_store=None):
    from .adapter import CustomHTTPAdapter

    return CustomHTTPAdapter(config)


definition = AdapterDefinition(
    AdapterType.CUSTOM_HTTP,
    __file__,
    create,
    requires_key=False,
    native=True,
    resumable_poll=True,
    dynamic_parameters=True,
    validate_config=validate_config,
    preserve_version_path=True,
)
