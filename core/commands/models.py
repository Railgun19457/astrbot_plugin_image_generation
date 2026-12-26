"""Models command handlers."""

from __future__ import annotations

from astrbot.api.event import AstrMessageEvent

from ..shared.logging import (
    log_prefix,
)

LOG = log_prefix("Command")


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

    message_str = (event.message_str or "").strip()
    cmd_parts = message_str.split(maxsplit=1)
    if args := event.get_extra("image_generation_args"):
        cmd_parts = ["生图模型", args]
    arg_text = cmd_parts[1].strip() if len(cmd_parts) > 1 else ""
    tokens = arg_text.split() if arg_text else []

    if not tokens:
        if not models:
            yield event.plain_result(
                f"📋 当前没有配置可用模型\n\n当前使用: {effective_model or '未配置'}"
            )
            return

        lines = ["📋 可用模型列表:"]
        for idx, model in enumerate(models, 1):
            markers: list[str] = []
            if model == effective_model:
                markers.append("当前")
            if model == global_model:
                markers.append("全局默认")
            suffix = f" [{' / '.join(markers)}]" if markers else ""
            p = self.config_manager.catalog[model]
            if not p["enabled"]:
                suffix += " [已停用]"
            elif not p["selectable"]:
                suffix += " [限制主动选择]"
            lines.append(f"{idx}. {model}{suffix}")
            details = [
                p["display_name"],
                "、".join(p["aliases"]),
                p["description"],
                " ".join(
                    "/" + alias
                    for alias, (_, params, _) in self.config_manager.shortcuts.items()
                    if params.model == model
                ),
            ]
            if any(details):
                lines.append(
                    "   "
                    + " · ".join(filter_text for filter_text in details if filter_text)
                )

        if is_override_valid:
            lines.append(f"\n当前会话: {effective_model}（独立配置）")
            lines.append(f"全局默认: {global_model}")
        elif session_override:
            lines.append(
                f"\n当前会话: {effective_model}（原绑定 {session_override} 已失效，已回退全局默认）"
            )
        else:
            lines.append(f"\n当前会话: {effective_model}（跟随全局默认）")
        lines.extend(
            [
                "",
                "用法: /生图:别名 提示词 或 /生图 --model 供应商/模型 提示词",
                "/生图模型 <序号> - 为当前会话切换模型",
                "/生图模型 重置 - 当前会话恢复跟随全局默认",
                "/生图模型 全局 <序号> - 切换全局默认模型（仅管理员）",
            ]
        )
        yield event.plain_result("\n".join(lines))
        return

    first = tokens[0].lower()
    if first in {"重置", "默认", "恢复", "reset", "default"}:
        removed = self.router.reset_session_model(origin)
        if removed:
            yield event.plain_result(
                f"✅ 当前会话已恢复跟随全局默认模型: {global_model}"
            )
        else:
            yield event.plain_result(
                f"ℹ️ 当前会话本来就跟随全局默认模型: {global_model}"
            )
        return

    if first in {"全局", "global"}:
        if not self.commands.is_usage_limit_admin(event):
            yield event.plain_result("❌ 仅管理员可切换全局默认模型")
            return
        if len(tokens) < 2:
            yield event.plain_result("❌ 用法: /生图模型 全局 <序号>")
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
        yield event.plain_result(f"✅ 全局默认模型已切换: {raw_model}")
        return

    try:
        index = int(tokens[0]) - 1
    except ValueError:
        yield event.plain_result(
            "❌ 无效参数\n用法:\n"
            "/生图模型 <序号> - 切换当前会话模型\n"
            "/生图模型 重置 - 恢复跟随全局默认\n"
            "/生图模型 全局 <序号> - 切换全局默认（管理员）"
        )
        return

    if not (0 <= index < len(models)):
        yield event.plain_result("❌ 无效的序号")
        return

    raw_model = models[index]
    p = self.config_manager.catalog[raw_model]
    if not p["enabled"] or (
        not p["selectable"] and not self.commands.is_usage_limit_admin(event)
    ):
        yield event.plain_result("❌ 该模型不允许手动切换")
        return
    self.router.set_session_model(origin, raw_model)
    yield event.plain_result(
        f"✅ 当前会话模型已切换: {raw_model}\n"
        f"（仅本会话生效；发送 /生图模型 重置 可恢复跟随全局默认）"
    )
