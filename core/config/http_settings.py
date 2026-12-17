"""Validate advanced provider options without contacting a remote service."""

from __future__ import annotations

import json
import math

from ..adapters.http_transport import ProtocolError, endpoint_url


def _object(data, key):
    value = data.get(key)
    if value is None or value == "":
        return {}
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise ValueError(f"{key} JSON 格式错误") from None
    if not isinstance(value, dict):
        raise ProtocolError(f"{key} 应为 JSON 对象")
    return value


def state_map(poll):
    states = {}
    for label in ("pending", "running", "success", "failure", "cancelled"):
        mapping = poll.get(label + "_states", [label])
        if not isinstance(mapping, list) or any(
            type(v) not in (str, int, bool, float) for v in mapping
        ):
            raise ValueError("状态映射应为简单值列表")
        for value in mapping:
            token = json.dumps(value)
            if token in states:
                raise ValueError("远端状态映射重复")
            states[token] = label
    if "success" not in states.values():
        raise ValueError("远端成功状态不可为空")
    return states


def validate_http(provider):
    discovery = _object(provider, "discovery_json")
    if discovery and (
        not discovery.get("endpoint")
        or discovery.get("method", "GET") not in ("GET", "POST")
    ):
        raise ValueError("模型发现需要 endpoint 和 GET 或 POST 方法")
    if provider.get("__template_key") != "custom_http":
        return
    mode = provider.get("request_mode", "sync")
    if mode not in ("sync", "async"):
        raise ValueError("request_mode 应为 sync 或 async")
    stages = {
        name: _object(provider, name + "_json")
        for name in ("submit", "edit", "download_headers")
    }
    if mode == "async":
        stages.update(
            {
                name: _object(provider, name + "_json")
                for name in ("poll", "result", "cancel")
            }
        )
        poll = stages["poll"]
        if (
            not poll.get("endpoint")
            or not poll.get("status_path")
            or not stages["submit"].get("task_id_path")
        ):
            raise ValueError("请设置 task_id_path、轮询 endpoint 和 status_path")
        state_map(poll)
        interval = poll.get("interval_seconds", 5)
        if (
            type(interval) not in (int, float)
            or not math.isfinite(interval)
            or not 0.1 <= interval <= 86400
        ):
            raise ValueError("轮询间隔应为 0.1 至 86400 秒")
        cancel = stages["cancel"]
        if cancel.get("enabled") and not cancel.get("endpoint"):
            raise ValueError("启用取消需要提供取消接口")
    for name, stage in stages.items():
        if name == "download_headers":
            continue
        if not isinstance(stage.get("endpoint", ""), str) or str(
            stage.get("method", "GET")
        ).upper() not in {"GET", "POST", "PUT", "PATCH", "DELETE"}:
            raise ValueError(f"{name} 地址或方法无效")
        for field in ("enabled", "confirm_on_http", "send_body"):
            if field in stage and type(stage[field]) is not bool:
                raise ValueError(f"{name}.{field} 应为布尔值")
        if "codes" in stage and (
            not isinstance(stage["codes"], list)
            or not stage["codes"]
            or any(
                type(code) is not int or code < 200 or code >= 300
                for code in stage["codes"]
            )
        ):
            raise ValueError(f"{name}.codes 应为成功状态码列表")
        for field in ("headers", "query"):
            if field in stage and not isinstance(stage[field], dict):
                raise ValueError(f"{name}.{field} 应为对象")
    if mode == "async":
        base = provider.get("base_url", "")
        context = {
            "task_id": "preview",
            "model": "example-model-v1",
            "api_key": "preview",
        }
        try:
            origin = endpoint_url(
                base,
                stages["submit"].get("endpoint", provider.get("endpoint", "")),
                context,
            ).origin()
            for name in ("poll", "result", "cancel", "edit"):
                if (path := stages[name].get("endpoint")) and endpoint_url(
                    base, path, context
                ).origin() != origin:
                    raise ValueError
        except (TypeError, ValueError):
            raise ValueError(
                "异步接口地址无效；各阶段请使用相同来源和固定域名"
            ) from None
