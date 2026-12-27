"""Models command handlers."""

from __future__ import annotations

from collections import Counter

from astrbot.api.event import AstrMessageEvent

from ..shared.logging import (
    log_prefix,
)

LOG = log_prefix("Command")


def _format_model_name(config_manager, key: str, dup_names: set[str]) -> str:
    if route := config_manager.route_options.get(key):
        return route.get("display_name") or key
    if profile := config_manager.catalog.get(key):
        base = profile.get("display_name") or profile.get("logical_id") or key
        if base.casefold() in dup_names and "/" in key:
            provider = key.split("/", 1)[0]
            return f"{provider} / {base}"
        return base
    return key


async def model_command(self, event: AstrMessageEvent):
    """View or switch the image generation model for current session or globally."""
    # Command replies must not fall through to the default LLM request.
    event.stop_event()
    origin = event.unified_msg_origin
    models, effective_model, global_model = self.router.get_generation_models(origin)
    if not self.config_manager.adapter_config and not models:
        yield event.plain_result("❌ 适配器未初始化")
        return

    session_override = self.session_model_store.get(origin)
    is_override_valid = bool(session_override and session_override in models)

    base_counts = Counter()
    for key in models:
        if key in self.config_manager.catalog:
            p = self.config_manager.catalog[key]
            base = p.get("display_name") or p.get("logical_id") or key
            base_counts[base.casefold()] += 1
    dup_names = {name for name, count in base_counts.items() if count > 1}

    def label_for(key: str) -> str:
        return _format_model_name(self.config_manager, key, dup_names)

    message_str = (event.message_str or "").strip()
    cmd_parts = message_str.split(maxsplit=1)
    if args := event.get_extra("image_generation_args"):
        cmd_parts = ["生图模型", args]
    arg_text = cmd_parts[1].strip() if len(cmd_parts) > 1 else ""
    tokens = arg_text.split() if arg_text else []

    if not tokens:
        if not models:
            yield event.plain_result("📋 当前没有配置可用模型")
            return

        current_label = label_for(effective_model) if effective_model else "未配置"
        lines = [f"📋 可用模型（当前：{current_label}）"]
        saw_route = False
        saw_model = False
        for idx, model in enumerate(models, 1):
            p = (
                self.config_manager.route_options.get(model)
                or self.config_manager.catalog[model]
            )
            is_route = p.get("type") == "route"
            if is_route:
                saw_route = True
            elif saw_route and not saw_model:
                lines.append("")
                saw_model = True
            name = label_for(model)
            extras: list[str] = []
            if aliases := p.get("aliases"):
                extras.append("别名: " + "、".join(aliases))
            if shortcut_names := [
                "/" + alias
                for alias, (_, params, _) in self.config_manager.shortcuts.items()
                if params.model == model
            ]:
                extras.append(" ".join(shortcut_names))
            extra_text = f"（{' · '.join(extras)}）" if extras else ""

            tags: list[str] = []
            if p.get("type") == "route":
                tags.append("路由")
            if model == effective_model and model == global_model:
                tags.append("当前/默认")
            else:
                if model == effective_model:
                    tags.append("当前")
                if model == global_model:
                    tags.append("默认")
            tag_text = f" [{' '.join(tags)}]" if tags else ""
            lines.append(f"{idx}. {name}{extra_text}{tag_text}")

        if session_override and not is_override_valid:
            lines.append(
                f"\n⚠️ 原绑定 {session_override} 已失效，发送 /生图模型 重置 恢复"
            )
        lines.append("\n用法：/生图模型 <序号> | 重置 | 全局 <序号>")
        yield event.plain_result("\n".join(lines))
        return

    first = tokens[0].lower()
    if first in {"重置", "默认", "恢复", "reset", "default"}:
        removed = self.router.reset_session_model(origin)
        target_label = label_for(global_model) if global_model else "未配置"
        if removed:
            yield event.plain_result(f"✅ 已恢复跟随全局默认：{target_label}")
        else:
            yield event.plain_result(f"ℹ️ 当前已跟随全局默认：{target_label}")
        return

    if first in {"全局", "global"}:
        if not self.commands.is_usage_limit_admin(event):
            yield event.plain_result("❌ 仅管理员可切换全局默认模型")
            return
        if len(tokens) < 2:
            yield event.plain_result("❌ 用法：/生图模型 全局 <序号>")
            return
        try:
            index = int(tokens[1]) - 1
        except ValueError:
            yield event.plain_result("❌ 请输入有效的数字序号")
            return
        if not (0 <= index < len(models)):
            yield event.plain_result("❌ 无效的序号")
            return
        raw_model = models[index]
        await self.switch_generation_model(raw_model)
        yield event.plain_result(f"✅ 已切换全局默认：{label_for(raw_model)}")
        return

    try:
        index = int(tokens[0]) - 1
    except ValueError:
        yield event.plain_result("❌ 用法：/生图模型 <序号> | 重置 | 全局 <序号>")
        return

    if not (0 <= index < len(models)):
        yield event.plain_result("❌ 无效的序号")
        return

    raw_model = models[index]
    self.router.set_session_model(origin, raw_model)
    yield event.plain_result(f"✅ 已切换会话模型：{label_for(raw_model)}")
