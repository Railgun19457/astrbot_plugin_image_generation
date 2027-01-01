"""Preflight all files before writing. Each replacement is independently restartable."""

import hashlib
import json
from pathlib import Path

from ..config.validator import normalize_settings, validate_settings
from ..shared.atomic import write_atomic
from . import v2
from .v1 import config, credentials, tasks


def backup(path, content):
    folder = path.parent / "migration_backups"
    folder.mkdir(mode=0o700, exist_ok=True)
    digest = hashlib.sha256(content).hexdigest()
    target = folder / f"{path.name}.{digest}.bak"
    if not target.exists():
        write_atomic(target, content)
    if target.read_bytes() != content:
        raise OSError(f"{path.name} 备份校验失败")


def migrate(directory: Path, panel=None):
    changes = []
    legacy_settings = {}
    settings = {}
    for name, schema in (
        ("settings.json", config),
        ("generation_tasks.json", tasks),
        ("generation_tasks.json.pending", tasks),
        ("generation_tasks.quota.json", tasks),
        ("generation_tasks.quota.json.pending", tasks),
    ):
        path = directory / name
        if not path.exists():
            if schema is config and panel:
                legacy = {
                    k: panel[k]
                    for k in ("enable_llm_tool", "generation_task_history")
                    if panel.get(k) is not None
                }
                if legacy:
                    data = normalize_settings(v2.upgrade(config.upgrade(legacy, {})))
                    changes.append((path, None, data))
            continue
        original = path.read_bytes()
        data = json.loads(original.decode("utf-8-sig"))
        if not isinstance(data, dict):
            raise TypeError(f"{name} 格式无效")
        version = data.get("schema_version", 0)
        if "schema_version" in data and version == 0:
            raise ValueError(f"{name} 版本无效")
        if type(version) is not int or version not in (0, 1, 2):
            raise ValueError(f"{name} 版本不受支持")
        if version == 0:
            data = (
                config.upgrade(data, panel or {})
                if schema is config
                else tasks.upgrade(data)
            )
        if schema is config:
            legacy_format = version < 2
            if legacy_format:
                legacy_settings = data
                data = v2.upgrade(data)
            if legacy_format or v2.normalize_specs(data):
                v2.preflight(data, directory)
                changes.append((path, original, data))
            else:
                validate_settings(data)
            settings = data
        else:
            tasks.validate(data)
            if version < 2:
                changes.append((path, original, v2.upgrade_tasks(data, settings)))
    for _, _, candidate in changes:
        json.dumps(candidate, allow_nan=False)
    for path, original, _ in changes:
        if original is not None:
            backup(path, original)
    credentials.upgrade(directory, legacy_settings, backup)
    if legacy_settings:
        for path, _, data in changes:
            if path.name == "settings.json":
                for old, new in zip(
                    legacy_settings.get("api_providers", []),
                    data["providers"],
                    strict=True,
                ):
                    if "__oauth_id" in old:
                        new["config"]["__oauth_id"] = old["__oauth_id"]
                        new["config"].pop("auth_profile", None)
    for path, original, data in changes:
        updated = json.dumps(
            data, ensure_ascii=False, indent=2, allow_nan=False
        ).encode()
        if (path.read_bytes() if path.exists() else None) != original:
            raise RuntimeError(f"{path.name} 在迁移时被修改")
        write_atomic(path, updated)
