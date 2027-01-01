"""Convert standalone settings without changing public model selectors."""

from copy import deepcopy
from uuid import NAMESPACE_URL, uuid5


def normalize_specs(settings):
    """Upgrade pre-release Custom HTTP declarations in existing v2 files too."""
    changed = False
    for provider in settings.get("providers", []):
        if provider["type"] != "custom_http":
            continue
        for model in provider["models"]:
            for spec in model.get("specs", {}).values():
                if spec.get("type") == "number":
                    spec["type"] = "float"
                    changed = True
                if "enum" in spec:
                    spec.setdefault("options", spec.pop("enum"))
                    changed = True
    return changed


def upgrade(data):
    data = deepcopy(data)
    if "providers" in data:
        raise ValueError("settings.json 混用了两个版本的供应商配置")
    providers = []
    for i, row in enumerate(data.pop("api_providers", [])):
        kind = row.pop("__template_key")
        name = row.pop("name").strip()
        uid = (
            row.pop("id", None)
            or row.get("__oauth_id")
            or uuid5(NAMESPACE_URL, f"image-generation/{kind}/{name.casefold()}").hex
        )
        defaults = {}
        if "negative_prompt" in row:
            defaults["negative_prompt"] = row.pop("negative_prompt")
        if kind == "siliconflow_adapter":
            if steps := row.pop("num_inference_steps", 0):
                defaults["steps"] = int(steps)
            scale = row.pop("guidance_scale", None)
            if scale not in (None, ""):
                defaults["cfg_scale"] = float(scale)
        if kind == "comfyui" and isinstance(row.get("workflow_file"), str):
            raw = row.pop("workflow_file")
            row["workflow_file"] = [raw] if raw else []
        profiles = row.pop("model_profiles", {})
        models = []
        for mid in row.pop("available_models", []):
            profile = profiles.pop(mid, {})
            specs = profile.pop("parameters", {})
            parameters = {}
            model = {"id": mid, "capabilities": profile, "parameters": parameters}
            if "enabled" in profile:
                model["enabled"] = profile.pop("enabled")
            if specs:
                model["specs"] = specs
            models.append(model)
        if profiles:
            raise ValueError(f"providers[{i}].model_profiles 存在未绑定模型，请先核对")
        providers.append(
            {
                "id": uid,
                "type": kind,
                "name": name,
                "enabled": row.pop("enabled", True),
                "config": row,
                "defaults": defaults,
                "models": models,
            }
        )
    settings = dict(data, providers=providers, schema_version=2)
    normalize_specs(settings)
    return settings


def upgrade_tasks(data, settings):
    channels = {
        f"{p['name']}/{m['id']}": p["id"]
        for p in settings.get("providers", [])
        for m in p["models"]
    }
    for task in data["tasks"]:
        # V1 did not journal every dispatch. Absence of an attempt cannot prove
        # that a running task never reached the upstream.
        if task.get("status") == "running" and not any(
            (task.get("remote_jobs") or {}).values()
        ):
            task["status"] = "cancelling"
        task["provider_id"] = channels.get(task.get("model"), "")
        if size := task.pop("native_size", ""):
            task["requested_pixels"] = task.get("requested_pixels") or size
        task.update(
            negative_prompt=None,
            parameters={},
            effective_parameters=None,
        )
    data["schema_version"] = 2
    return data


def preflight(data, directory):
    """Resolve references in memory before any credential or settings write."""
    import json

    from ...config.bindings import invalid_bindings
    from ...config.manager import ConfigManager
    from ...config.validator import normalize_settings

    settings = normalize_settings(data)
    manager = ConfigManager(settings)
    path = directory / "session_models.json"
    bindings = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    if not isinstance(bindings, dict) or not isinstance(
        bindings.get("sessions", bindings), dict
    ):
        raise ValueError("session_models.json 结构无效")
    invalid = invalid_bindings(
        settings, bindings.get("sessions", bindings), manager.catalog, manager.routes
    )
    if invalid:
        from astrbot.api import logger

        logger.warning(
            f"迁移保留了 {len(invalid)} 个失效的模型引用，请在控制台检查模型和会话绑定"
        )
