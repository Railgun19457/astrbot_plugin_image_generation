"""Presets command handlers."""

from __future__ import annotations

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from ..shared.logging import (
    log_prefix,
    mask_sensitive,
    safe_log_text,
)

LOG = log_prefix("Command")


async def preset_command(self, event: AstrMessageEvent):
    """Manage image generation presets."""
    # Command replies must not fall through to the default LLM request.
    event.stop_event()
    user_id = event.unified_msg_origin
    masked_uid = mask_sensitive(user_id)
    message_str = (event.message_str or "").strip()
    logger.debug(
        f"{LOG} 收到预设指令: 用户={masked_uid}，输入={safe_log_text(message_str)}"
    )

    parts = message_str.split(maxsplit=1)
    cmd_text = event.get_extra("image_generation_args") or (
        parts[1].strip() if len(parts) > 1 else ""
    )

    if not cmd_text:
        if not self.config_manager.presets and not self.config_manager.personas:
            yield event.plain_result("📋 当前没有预设或人设")
            return
        shortcuts = {}
        for alias, (target, params, _) in self.config_manager.shortcuts.items():
            for kind, entries in (
                ("preset", params.presets),
                ("persona", params.personas),
            ):
                for name in entries:
                    shortcuts.setdefault((kind, name), []).append("/" + alias)
        preset_list = []
        if self.config_manager.presets:
            preset_list.append("📋 预设列表:")
        for idx, (name, preset) in enumerate(self.config_manager.presets.items(), 1):
            display = (
                preset.prompt[:20] + "..." if len(preset.prompt) > 20 else preset.prompt
            )
            image_mark = " [图]" if preset.image else ""
            aliases = " ".join(shortcuts.get(("preset", name), []))
            suffix = f" {aliases}" if aliases else ""
            preset_list.append(f"{idx}. {name}：{display}{image_mark}{suffix}")

        if self.config_manager.personas:
            if preset_list:
                preset_list.append("")
            preset_list.append("👤 人设列表:")
            for idx, (name, persona) in enumerate(
                self.config_manager.personas.items(), 1
            ):
                display = (
                    persona.prompt[:20] + "..."
                    if len(persona.prompt) > 20
                    else persona.prompt
                )
                image_mark = (
                    f" [{len(persona.references)}图]" if persona.references else ""
                )
                aliases = " ".join(shortcuts.get(("persona", name), []))
                suffix = f" {aliases}" if aliases else ""
                preset_list.append(f"{idx}. {name}：{display}{image_mark}{suffix}")
        yield event.plain_result("\n".join(preset_list))
        return

    if cmd_text.startswith("添加 "):
        preset_text = cmd_text[3:].strip()
        delimiter_positions = [
            (index, delimiter)
            for index, delimiter in (
                (preset_text.find(":"), ":"),
                (preset_text.find("："), "："),
            )
            if index >= 0
        ]
        if delimiter_positions:
            split_index, _ = min(delimiter_positions, key=lambda item: item[0])
            name = preset_text[:split_index].strip()
            prompt = preset_text[split_index + 1 :].strip()
            if not name or not prompt:
                yield event.plain_result("❌ 格式错误: /预设 添加 名称:内容")
                return
            try:
                self.config_manager.save_preset_template(name=name, prompt=prompt)
            except ValueError as exc:
                yield event.plain_result(
                    f"❌ 预设保存失败：{exc}。请更换预设名称或检查快捷指令。"
                )
                return
            except OSError:
                yield event.plain_result(
                    "❌ 预设保存失败，请检查配置目录权限和磁盘空间。"
                )
                return
            yield event.plain_result(f"✅ 预设已添加: {name}")
        else:
            yield event.plain_result("❌ 格式错误: /预设 添加 名称:内容")
    elif cmd_text.startswith("删除 "):
        name = cmd_text[3:].strip()
        if not name:
            yield event.plain_result("❌ 格式错误: /预设 删除 名称")
            return
        try:
            removed = self.config_manager.delete_preset(name)
        except ValueError as exc:
            yield event.plain_result(f"❌ 请先解除快捷指令引用：{exc}")
            return
        yield event.plain_result(
            f"✅ 预设已删除: {name}" if removed else f"❌ 预设不存在: {name}"
        )
    else:
        yield event.plain_result(
            "❌ 用法：/预设 | /预设 添加 名称:内容 | /预设 删除 名称"
        )
