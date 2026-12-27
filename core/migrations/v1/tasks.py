"""Upgrade released task snapshots without replaying external effects."""

from .usage import normalize_quota


def rows(value):
    if isinstance(value, dict):
        value = list(value.values())
    if not isinstance(value, list) or not all(isinstance(v, dict) for v in value):
        raise ValueError("生图记录结构无效")
    return value


def upgrade(data):
    if type(data.get("version", 1)) is not int or data.get("version", 1) != 1:
        raise ValueError("不支持的生图记录版本")
    tasks = rows(data["tasks"])
    if "snapshot_id" in data:
        # The previous checkpoint writer already stored receipts and quota
        # ownership. Only move its version marker to the file level.
        if not isinstance(data["snapshot_id"], str) or not data["snapshot_id"]:
            raise ValueError("生图记录快照 ID 无效")
        for task in tasks:
            version = task.pop("schema_version", None)
            if type(version) is not int or version != 2:
                raise ValueError("不支持的生图任务版本")
            normalize_quota(task)
        data.pop("version", None)
        return {**data, "schema_version": 1, "tasks": tasks}

    for task in tasks:
        task["items"] = rows(task.get("items", []))
        normalize_quota(task)
        paths = task.get("result_paths", [])
        sent = task.get("delivered_paths", [])
        if not all(
            isinstance(group, list) and all(isinstance(p, str) for p in group)
            for group in (paths, sent)
        ):
            raise ValueError("生图记录图片路径无效")
        if task.get("status") in ("queued", "running", "cancelling"):
            # Normal interruption handling closes the task and settles reservations.
            task["status"] = "cancelling"
            task["result_count"] = max(len(paths), int(task.get("result_count", 0)))
            task["pending_paths"] = paths
        elif task.get("status") == "succeeded":
            unknown = [p for p in paths if p not in sent]
            task["sending_paths"] = unknown
            task["delivered"] = bool(paths) and not unknown
            task["delivery_receipts"] = [
                {
                    "paths": group,
                    "state": state,
                    "at": task.get("delivered_at") or "" if state == "sent" else "",
                }
                for group, state in ((sent, "sent"), (unknown, "unknown"))
                if group
            ]
    return {"schema_version": 1, "tasks": tasks}


def validate(data):
    tasks = data["tasks"]
    if not isinstance(tasks, list):
        raise TypeError("任务列表无效")
    seen = set()
    for task in rows(tasks):
        key = task.get("task_id")
        if (
            not isinstance(key, str)
            or not key.strip()
            or key.strip() in seen
            or key in (".", "..")
            or any(c in key for c in ("/", "\\", ":"))
        ):
            raise ValueError("生图任务 ID 缺失或重复")
        seen.add(key.strip())
        if not isinstance(task.get("items", []), list):
            raise TypeError("任务子请求格式无效")
