"""Model discovery is independent of the generation protocol."""

import json


def json_object(data, key):
    value = data.get(key)
    if value is None or value == "":
        return {}
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError(f"{key} JSON 格式错误") from None
    if not isinstance(value, dict):
        raise ValueError(f"{key} 应为 JSON 对象")
    return value


def validate_discovery(provider):
    discovery = json_object(provider, "discovery_json")
    if discovery and (
        not discovery.get("endpoint")
        or discovery.get("method", "GET") not in ("GET", "POST")
    ):
        raise ValueError("模型发现需要 endpoint 和 GET 或 POST 方法")
