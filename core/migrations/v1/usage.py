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


def has_reservation_owner(record):
    return bool(
        record.quota_scopes
        or record.reserved_count
        or (record.quota_version == 1 and record.usage_scope)
    )


def reservation_scopes(record, group_scope, group_enabled):
    if record.quota_version == 1:
        # Only the original session is known. Never infer a user from it.
        if record.usage_scope and (record.reserved_count or group_enabled):
            return {"session": record.usage_scope}
        return {}
    scopes = dict(record.quota_scopes)
    if record.quota_version == 2 and "group" in scopes:
        scopes["group"] = group_scope(scopes["group"])
    return scopes


def reservation_exempt(record, is_limit_exempt):
    if record.quota_version == 1:
        return is_limit_exempt(record.usage_scope, is_admin=record.is_usage_limit_admin)
    return record.quota_exempt
