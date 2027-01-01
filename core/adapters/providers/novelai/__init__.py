"""NovelAI V5 constraints. No transport imports during catalog construction."""

from ....shared.types import AdapterType
from ...definition import AdapterDefinition, ExecutionPolicy, SizeConstraints

LIMITS = SizeConstraints(64, 64, 1600, 1600, 64, 64, 1, 1048576)
NOVELAI_ASPECT_CANVASES: dict[str, tuple[int, int]] = {
    "1:1": (1024, 1024),
    "2:3": (832, 1216),
    "3:2": (1216, 832),
    "3:4": (832, 1216),
    "4:3": (1216, 832),
    "4:5": (832, 1024),
    "5:4": (1024, 832),
    "9:16": (768, 1344),
    "16:9": (1344, 768),
    "21:9": (1344, 576),
}


def resolve_size(ratio, resolution):
    if ratio in NOVELAI_ASPECT_CANVASES:
        width, height = NOVELAI_ASPECT_CANVASES[ratio]
    elif ratio and ":" in ratio:
        w, h = map(int, ratio.split(":"))
        if min(w, h) <= 0:
            raise ValueError("无效比例")
        candidates = (
            (a, b)
            for a in range(64, 1601, 64)
            for b in range(64, 1601, 64)
            if a * b <= 1048576
        )
        width, height = min(
            candidates,
            key=lambda size: (abs(size[0] * h / (size[1] * w) - 1), -size[0] * size[1]),
        )
    else:
        width, height = 832, 1216
    return f"{width}x{height}"


def describe(config, model):
    edit = config.get("reference_mode") == "img2img"
    return {"max_refs": 1 if edit else 16, "edit": edit, "gif": False}


def validate_parameters(traits, count, values):
    outfits = values.get("extra_novelai_outfit_count", 0)
    if outfits and (traits["edit"] or outfits > count):
        raise ValueError("服装参考仅限精准参考模式，数量不能超过输入图片数")


def create(config, *, oauth_store=None):
    from .adapter import NovelAIAdapter

    return NovelAIAdapter(config)


definition = AdapterDefinition(
    AdapterType.NOVELAI,
    __file__,
    create,
    preserve_version_path=True,
    native=True,
    policy=ExecutionPolicy(
        retry=False, cross_channel=False, fallback=False, target=False, resume=False
    ),
    sizes=LIMITS,
    resolve_size=resolve_size,
    describe=describe,
    validate_parameters=validate_parameters,
)
