"""Request constraints shared by selection, preview, execution and recovery."""

from dataclasses import dataclass, field

from ..shared.constants import UNSPECIFIED_OPTION
from ..shared.types import ResolvedRequest
from .parameters import resolve_parameters
from .size import select_size


@dataclass(frozen=True, kw_only=True)
class RequestRequirements:
    references: int = 0
    gif: bool = False
    ratio: str = ""
    resolution: str = ""
    edit: bool = False
    pixels: str = ""
    negative_prompt: str | None = None
    parameters: dict = field(default_factory=dict)
    llm: bool = False

    @classmethod
    def from_task(cls, task):
        return cls(
            references=task.reference_image_count,
            gif=task.gif_requested,
            ratio=task.aspect_ratio,
            resolution=task.resolution,
            edit=task.strict_edit,
            pixels=task.requested_pixels,
            negative_prompt=task.negative_prompt,
            parameters=task.parameters,
            llm=task.source == "LLM工具",
        )

    def incompatible(self, profile):
        try:
            self.resolve(profile)
        except ValueError as exc:
            return str(exc)
        return ""

    def resolve(self, profile, *, snapshot=None) -> ResolvedRequest:
        count = self.references
        ratio, resolution, pixels = self.ratio, self.resolution, self.pixels
        if snapshot is None:
            negative, values = resolve_parameters(
                profile, self.negative_prompt, self.parameters, llm=self.llm
            )
        else:
            negative, values = resolve_parameters(
                profile, snapshot.negative_prompt, snapshot.parameters, snapshot=True
            )
        definition = profile["_definition"]
        if definition.validate_parameters:
            definition.validate_parameters(profile["_traits"], count, values)
        if not profile["enabled"]:
            raise ValueError("模型已停用")
        if self.edit and (not count or not profile["edit"]):
            raise ValueError("编辑需要参考图和支持编辑的模型")
        if count and profile["references"] == "none":
            raise ValueError("模型不接受参考图")
        if (
            (not count and profile["references"] == "required")
            or (count and count < profile["min_refs"])
            or (profile["max_refs"] and count > profile["max_refs"])
        ):
            raise ValueError("参考图数量不满足模型限制")
        if not count and not profile["text_to_image"]:
            raise ValueError("模型不支持文生图")
        if self.gif and not profile["gif"]:
            raise ValueError("模型不支持 GIF")
        if snapshot is not None:
            size = snapshot.native_size
            if (
                profile["native"]
                and profile["size_policy"] == "fixed"
                and size != select_size(profile, ratio, resolution)
            ):
                raise ValueError("原任务尺寸与当前固定尺寸不符")
            if size:
                definition.sizes.check(*map(int, size.split("x")))
                if profile["sizes"] and size not in profile["sizes"]:
                    raise ValueError("原任务尺寸已不可用")
            if pixels and not profile["native"]:
                raise ValueError("模型不再支持原生尺寸")
        else:
            size = select_size(profile, ratio, resolution, pixels)
        resolved = ResolvedRequest(size, negative, values)
        if pixels or (profile["native"] and profile["size_policy"] == "fixed"):
            return resolved
        for value, name in ((ratio, "aspect_ratios"), (resolution, "resolutions")):
            support = (
                "supports_ratio" if name == "aspect_ratios" else "supports_resolution"
            )
            if value and value != UNSPECIFIED_OPTION and not profile[support]:
                raise ValueError("模型不支持指定宽高比或分辨率")
            if (
                value
                and value != UNSPECIFIED_OPTION
                and profile[name]
                and value not in profile[name]
            ):
                raise ValueError(f"尺寸不支持，可用值: {', '.join(profile[name])}")
        return resolved
