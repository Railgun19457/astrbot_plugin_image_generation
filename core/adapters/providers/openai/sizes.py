from ....shared.constants import UNSPECIFIED_OPTION

# GPT Image 2 / 2.5 size presets. Every edge is a multiple of 16, the
# longest edge is at most 3840, and total pixels stay within the
# documented 655,360-8,294,400 range.
RESOLUTION_SIZE_MAPS: dict[str, dict[str, str]] = {
    "1K": {
        "1:1": "1024x1024",
        "4:3": "1024x768",
        "3:4": "768x1024",
        "3:2": "1056x704",
        "2:3": "704x1056",
        "5:4": "1040x832",
        "4:5": "832x1040",
        "16:9": "1152x640",
        "9:16": "640x1152",
        "21:9": "1344x576",
    },
    "1.5K": {
        "1:1": "1536x1536",
        "4:3": "1536x1152",
        "3:4": "1152x1536",
        "3:2": "1536x1024",
        "2:3": "1024x1536",
        "5:4": "1520x1216",
        "4:5": "1216x1520",
        "16:9": "1536x864",
        "9:16": "864x1536",
        "21:9": "1680x720",
    },
    "2K": {
        "1:1": "2048x2048",
        "4:3": "2048x1536",
        "3:4": "1536x2048",
        "3:2": "2064x1376",
        "2:3": "1376x2064",
        "5:4": "2080x1664",
        "4:5": "1664x2080",
        "16:9": "2048x1152",
        "9:16": "1152x2048",
        "21:9": "2352x1008",
    },
    "4K": {
        "1:1": "2880x2880",
        "4:3": "3264x2448",
        "3:4": "2448x3264",
        "3:2": "3504x2336",
        "2:3": "2336x3504",
        "5:4": "3200x2560",
        "4:5": "2560x3200",
        "16:9": "3840x2160",
        "9:16": "2160x3840",
        "21:9": "3696x1584",
    },
}


def resolve_size(aspect_ratio: str | None, resolution: str | None) -> str | None:
    """Map the requested aspect ratio and resolution to an Images API size."""
    if resolution and resolution != UNSPECIFIED_OPTION:
        ratio = (
            aspect_ratio
            if aspect_ratio and aspect_ratio != UNSPECIFIED_OPTION
            else "1:1"
        )
        size_map = RESOLUTION_SIZE_MAPS.get(resolution)
        if size_map:
            return size_map.get(ratio, size_map["1:1"])

    return _map_aspect_ratio_to_size(aspect_ratio) or ""


def _map_aspect_ratio_to_size(aspect_ratio: str | None) -> str | None:
    """Map an aspect ratio to an OpenAI-supported size parameter."""
    if not aspect_ratio or aspect_ratio == UNSPECIFIED_OPTION:
        return None

    # Map unsupported ratios to the documented preset sizes. Custom
    # dimensions are not exposed by the plugin for this adapter.
    mapping = {
        "1:1": "1024x1024",
        "3:2": "1536x1024",
        "16:9": "1536x1024",
        "4:3": "1536x1024",
        "5:4": "1536x1024",
        "21:9": "1536x1024",
        "2:3": "1024x1536",
        "3:4": "1024x1536",
        "9:16": "1024x1536",
        "4:5": "1024x1536",
    }
    return mapping.get(aspect_ratio)
