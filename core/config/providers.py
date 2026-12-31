"""Compile settings into the runtime options used by adapters and routing."""

from ..adapters.registry import REGISTRY
from ..adapters.scheduling import SCHEDULE_FIELDS
from ..schema.compiler import validate_value, visible
from .http_settings import validate_discovery


def validate_providers(providers):
    names, ids = set(), set()
    for index, p in enumerate(providers):
        path = f"providers[{index}]"
        uid, name = p.get("id"), p.get("name")
        if not isinstance(uid, str) or not uid or uid in ids:
            raise ValueError(f"{path}.id 缺失或重复")
        if (
            not isinstance(name, str)
            or not name.strip()
            or name.strip() != name
            or name.casefold() in names
        ):
            raise ValueError(f"{path}.name 为空、重复或含首尾空格")
        if "/" in name:
            raise ValueError(f"{path}.name 不能含有 /")
        ids.add(uid)
        names.add(name.casefold())
        if p.get("type") not in REGISTRY or type(p.get("enabled")) is not bool:
            raise ValueError(f"{path} 类型或启用状态无效")
        config = p.get("config")
        if (
            not isinstance(config, dict)
            or not isinstance(p.get("defaults"), dict)
            or not isinstance(p.get("models"), list)
        ):
            raise ValueError(f"{path} 配置结构无效")
        definition = REGISTRY[p["type"]]
        schema = definition.schema
        fields = schema["items"]
        config_keys = {
            key
            for key, meta in fields.items()
            if meta.get("scope") not in {"provider", "defaults"}
        }
        allowed = (
            config_keys
            | {
                "model_cache",
                "cache_time",
                "discovered_ids",
                "discovery_json",
            }
            | SCHEDULE_FIELDS
        )
        if definition.oauth:
            allowed |= {"__oauth_id", "auth_profile"}
        if unknown := config.keys() - allowed:
            raise ValueError(f"{path}.config 未声明字段 {sorted(unknown)}")
        if unknown := p.keys() - {
            "type",
            "name",
            "id",
            "enabled",
            "models",
            "defaults",
            "config",
        }:
            raise ValueError(f"{path} 未声明字段 {sorted(unknown)}")
        values = {k: v.get("default") for k, v in fields.items()} | config
        for key, meta in fields.items():
            if key not in config_keys:
                continue
            if key in config:
                validate_value(f"{path}.config.{key}", meta, config[key])
            if (
                meta.get("required")
                and visible(meta, values)
                and values[key] in ("", None, [])
            ):
                raise ValueError(f"{path}.config.{key} 必填")

        validate_discovery(config)
        if definition.validate_config:
            definition.validate_config(config)
        for key, value in p["defaults"].items():
            if key == "negative_prompt" and "negative_prompt" in fields:
                if not isinstance(value, str):
                    raise ValueError(f"{path}.defaults.{key} 需要文本")
            elif key in schema.get("parameters", {}):
                validate_value(
                    f"{path}.defaults.{key}", schema["parameters"][key], value
                )
            else:
                raise ValueError(f"{path}.defaults.{key} 未声明")
        seen = set()
        for m in p["models"]:
            mid = m.get("id") if isinstance(m, dict) else None
            if (
                not isinstance(mid, str)
                or not mid.strip()
                or mid.strip() != mid
                or mid.casefold() in seen
            ):
                raise ValueError(f"{path}.models 模型 ID 为空或重复")
            if m.keys() - {"id", "enabled", "parameters", "specs", "capabilities"}:
                raise ValueError(f"{path}.models.{mid} 未知模型字段")
            if "enabled" in m and type(m["enabled"]) is not bool:
                raise ValueError(f"{path}.models.{mid}.enabled 必须是布尔值")
            if m.get("specs") and not definition.dynamic_parameters:
                raise ValueError(f"{path}.models.{mid} 不支持自定义参数声明")
            if mid in {"__proto__", "constructor", "prototype"}:
                raise ValueError(f"{path}.models.{mid} 是保留名称")
            seen.add(mid.casefold())
            if not all(
                isinstance(m.get(k, {}), dict)
                for k in ("capabilities", "parameters", "specs")
            ):
                raise ValueError(f"{path}.models.{mid} 覆盖项格式错误")
            if m.get("capabilities", {}).keys() & {
                "parameters",
                "values",
                "specs",
                "enabled",
            }:
                raise ValueError(f"{path}.models.{mid} 参数不能写入能力字段")
