"""Opaque references for unchanged credentials in dashboard drafts."""

import hashlib
import hmac
import secrets

from ..adapters.registry import REGISTRY

_KEY = secrets.token_bytes(32)
_PREFIX = "••••:"


def token(uid, value):
    digest = hmac.new(_KEY, f"{uid}:{value}".encode(), hashlib.sha256).hexdigest()
    return _PREFIX + digest[:24]


def mask(config):
    for provider in config.get("providers", []):
        values = provider["config"]
        for field, spec in REGISTRY[provider["type"]].schema["items"].items():
            if spec.get("secret") and field != "api_keys" and values.get(field):
                values[field] = token((provider["id"], field), values[field])
        if "api_keys" in values:
            values["api_keys"] = [
                token(provider["id"], key) for key in values["api_keys"]
            ]
    return config


def restore(config, current, *, discovery=False):
    saved = {p["id"]: p for p in current["providers"]}
    for p in config.get("providers", []):
        if (
            not isinstance(p, dict)
            or p.get("type") not in REGISTRY
            or not isinstance(p.get("id"), str)
            or not isinstance(p.get("config"), dict)
        ):
            raise ValueError("供应商格式无效")
        uid, values = p["id"], p["config"]
        if not isinstance(values.get("api_keys", []), list):
            raise ValueError("api_keys 格式无效")
        old = saved.get(uid, {})
        previous = old.get("config", {})
        keys = {token(uid, k): k for k in previous.get("api_keys", [])}
        for name, spec in REGISTRY[p["type"]].schema["items"].items():
            if name == "api_keys" or not spec.get("secret"):
                continue
            raw = values.get(name)
            if isinstance(raw, str) and raw.startswith(_PREFIX):
                if p["type"] != old.get("type") or raw != token(
                    (uid, name), previous.get(name)
                ):
                    raise ValueError(f"{name} 已变化，请重新填写")
                if name == "prompt_optimizer_api_key" and (
                    values.get("prompt_optimizer_base_url") or ""
                ) != (previous.get("prompt_optimizer_base_url") or ""):
                    raise ValueError("优化器地址已改变，请重新填写优化器密钥")
                values[name] = previous[name]
        restored = []
        for key in values.get("api_keys", []):
            if not isinstance(key, str):
                raise ValueError("密钥格式无效")
            if key.startswith(_PREFIX):
                if key not in keys or p["type"] != old.get("type"):
                    raise ValueError("密钥已变化，请刷新或重新填写")
                if discovery and any(
                    (values.get(k) or "") != (previous.get(k) or "")
                    for k in ("base_url", "proxy", "discovery_json")
                ):
                    raise ValueError("连接设置已改变，请先保存或重新输入密钥")
                key = keys[key]
            restored.append(key)
        if "api_keys" in values:
            values["api_keys"] = restored
