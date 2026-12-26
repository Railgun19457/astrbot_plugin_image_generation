"""Move profile credentials before publishing their new provider IDs."""

import json
import re
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from ...oauth.codex_oauth import (
    _PROVIDER_ID_RE,
    PROVIDER_ID_FIELD,
    CodexOAuthStore,
    _read_credentials,
)

_LEGACY_PROFILE_RE = re.compile(r"[^0-9A-Za-z_\-]+")


def _legacy_provider_id(profile: Any) -> str:
    name = _LEGACY_PROFILE_RE.sub("_", str(profile or "").strip()).strip("_")
    return uuid5(NAMESPACE_URL, f"astrbot-codex-oauth/{name[:64] or 'default'}").hex


def upgrade(directory, settings, backup):
    path = directory / "codex_oauth_credentials.json"
    providers = [
        p
        for p in settings.get("api_providers", [])
        if p.get("__template_key") == "codex_oauth"
    ]
    if not providers and not path.exists():
        return
    profiles = {}
    content = None
    if path.exists():
        content = path.read_bytes()
        profiles = json.loads(content.decode("utf-8-sig"))["profiles"]
        if not isinstance(profiles, dict) or not all(
            isinstance(p, dict) for p in profiles.values()
        ):
            raise TypeError("旧凭据格式无效")
        backup(path, content)
    store = CodexOAuthStore(directory)

    def install(creds):
        key = creds.provider_id
        if key in store._bindings:
            return
        if any((store.directory / key).glob("*.json")):
            raise ValueError("已有凭据无法读取，停止迁移")
        store._persist(creds)
        store._bindings[key] = creds

    seen = set()
    for profile, raw in profiles.items():
        key = _legacy_provider_id(profile)
        if key in seen:
            raise ValueError("旧凭据标识冲突")
        seen.add(key)
        creds = _read_credentials(key, raw)
        if source := store._find_grant(creds.refresh_token, creds.account_id):
            creds.grant_id = source.grant_id
        install(creds)
    occupied = {p.get(PROVIDER_ID_FIELD) for p in providers}
    for index, item in enumerate(providers):
        source_id = _legacy_provider_id(item.pop("auth_profile", None))
        if _PROVIDER_ID_RE.fullmatch(str(item.get(PROVIDER_ID_FIELD) or "")):
            continue
        target = source_id
        if target in occupied:
            target = uuid5(
                NAMESPACE_URL, f"astrbot-codex-binding/{source_id}/{index}"
            ).hex
            if source := store._bindings.get(source_id):
                install(store._copy(source, target))
        item[PROVIDER_ID_FIELD] = target
        occupied.add(target)
    if content is not None:
        if path.read_bytes() != content:
            raise RuntimeError("凭据在迁移期间被修改")
        path.unlink()
