"""Short-lived state of one adapter attempt, never part of the request data."""

from collections.abc import Callable
from dataclasses import dataclass, field

from .scheduling import Dispatch


@dataclass
class AttemptRuntime:
    retry_status_callback: Callable[[int, int], None] | None = field(
        default=None,
        repr=False,
        compare=False,
    )
    remote: dict = field(default_factory=dict, repr=False)
    checkpoint: Callable[[], None] | None = field(default=None, repr=False)
    preserving: Callable[[], bool] | None = field(default=None, repr=False)
    dispatch: Dispatch | None = field(default=None, repr=False, compare=False)
