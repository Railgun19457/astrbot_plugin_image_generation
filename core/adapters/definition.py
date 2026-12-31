"""Metadata available without importing a provider's protocol implementation."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any

from ..schema.compiler import compile_schema
from ..shared.types import AdapterType


@dataclass(frozen=True)
class ExecutionPolicy:
    retry: bool = True
    cross_channel: bool = True
    fallback: bool = True
    target: bool = True
    resume: bool = True

    def restrict(self, overrides):
        if (
            not isinstance(overrides, dict)
            or overrides.keys() - vars(self).keys()
            or any(type(v) is not bool for v in overrides.values())
        ):
            raise ValueError("执行策略无效")
        return {
            key: allowed and overrides.get(key, True)
            for key, allowed in vars(self).items()
        }


@dataclass(frozen=True)
class SizeConstraints:
    min_width: int = 16
    min_height: int = 16
    max_width: int = 16384
    max_height: int = 16384
    step_x: int = 1
    step_y: int = 1
    min_pixels: int = 1
    max_pixels: int = 40000000
    max_ratio: float = 1024

    def check(self, width, height):
        if not (
            self.min_width <= width <= self.max_width
            and self.min_height <= height <= self.max_height
            and self.min_pixels <= width * height <= self.max_pixels
            and not width % self.step_x
            and not height % self.step_y
            and max(width, height) <= self.max_ratio * min(width, height)
        ):
            raise ValueError(
                f"尺寸 {width}x{height} 超出限制，宽高步进 {self.step_x}×{self.step_y}，最大 {self.max_width}×{self.max_height}，最多 {self.max_pixels} 像素"
            )


@dataclass(frozen=True)
class AdapterDefinition:
    type: AdapterType
    module_file: str
    create: Callable
    preserve_version_path: bool = False
    oauth: bool = False
    requires_key: bool = True
    native: bool = False
    resumable_poll: bool = False
    dynamic_parameters: bool = False
    policy: ExecutionPolicy = ExecutionPolicy()
    sizes: SizeConstraints = SizeConstraints()
    resolve_size: Callable | None = None
    validate_parameters: Callable | None = None
    describe: Callable = lambda config, model: {}

    @cached_property
    def schema(self) -> dict[str, Any]:
        return compile_schema(Path(self.module_file).with_name("schema.json"))
