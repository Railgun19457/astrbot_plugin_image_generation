from ....shared.types import AdapterType
from ...definition import AdapterDefinition, SizeConstraints
from .sizes import resolve_size


def create(config, *, oauth_store=None):
    from .adapter import OpenAIAdapter

    return OpenAIAdapter(config)


definition = AdapterDefinition(
    AdapterType.OPENAI,
    __file__,
    create,
    native=True,
    resolve_size=resolve_size,
    sizes=SizeConstraints(
        step_x=16, step_y=16, max_width=3840, max_height=3840, max_pixels=8294400
    ),
    describe=lambda config, model: {
        "gif": config.get("auto_gif") is True or config.get("output_format") == "gif",
        "edit": True,
    },
)
