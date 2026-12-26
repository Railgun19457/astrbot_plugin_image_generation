"""Preserve reservation ownership for the original quota ledger."""


def normalize_quota(task):
    version = int(task.get("quota_version", 1))
    if version not in (1, 2, 3):
        raise ValueError("不支持的额度记录版本")
    task["quota_version"] = version
    # A missing settlement marker is not proof that a historical charge is due.
    if not {"quota_settled", "quota_released"} & task.keys():
        task["quota_state_unknown"] = True
    if version >= 2 and not isinstance(task.get("quota_scopes", {}), dict):
        raise ValueError("额度归属格式无效")
