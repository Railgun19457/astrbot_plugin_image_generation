"""Preflight all files before writing. Each replacement is independently restartable."""

import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .v1 import config, credentials, tasks
from .v2 import config as config_v2


def write_atomic(path: Path, content: bytes):
    with NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        tmp = Path(handle.name)
        try:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        except BaseException:
            handle.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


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
    for name, schema in (
        ("settings.json", config),
        ("generation_tasks.json", tasks),
        ("generation_tasks.json.pending", tasks),
        ("generation_tasks.quota.json", tasks),
        ("generation_tasks.quota.json.pending", tasks),
    ):
        path = directory / name
        if not path.exists():
            continue
        original = path.read_bytes()
        data = json.loads(original.decode("utf-8-sig"))
        if not isinstance(data, dict):
            raise TypeError(f"{name} 格式无效")
        version = data.get("schema_version", 0)
        if "schema_version" in data and version == 0:
            raise ValueError(f"{name} 版本无效")
        if type(version) is not int or version not in (
            (0, 1, 2) if schema is config else (0, 1)
        ):
            raise ValueError(f"{name} 版本不受支持")
        if version == 0:
            data = (
                config.upgrade(data, panel or {})
                if schema is config
                else schema.upgrade(data)
            )
        if schema is config and version < 2:
            config.validate(data)
            data = config_v2.upgrade(data)
        if version == 0 or (schema is config and version == 1):
            changes.append((path, original, data))
        schema.validate(data)
    for path, original, _ in changes:
        backup(path, original)
    settings = next(
        (data for path, _, data in changes if path.name == "settings.json"), {}
    )
    credentials.upgrade(directory, settings, backup)
    for path, original, data in changes:
        updated = json.dumps(
            data, ensure_ascii=False, indent=2, allow_nan=False
        ).encode()
        if path.read_bytes() != original:
            raise RuntimeError(f"{path.name} 在迁移时被修改")
        write_atomic(path, updated)
