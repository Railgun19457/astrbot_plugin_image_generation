from typing import Any

from ..shared.constants import UNSPECIFIED_OPTION


def is_explicit_size(value: Any) -> bool:
    """Return whether a size value should override preset template values.

    ``不指定`` means "send no size field", so it must not block a preset value.

    Args:
        value: Aspect ratio or resolution from a command, tool, or API caller.

    Returns:
        True when the value is a concrete user-provided size.
    """
    text = str(value or "").strip()
    return bool(text) and text != UNSPECIFIED_OPTION
