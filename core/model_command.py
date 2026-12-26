"""One host command, one permission chain. AstrBot strips the wake prefix."""

import re

from astrbot.core.star.filter.command import CommandFilter
from astrbot.core.star.filter.command_group import CommandGroupFilter
from astrbot.core.star.register.star_handler import (
    EventType,
    get_handler_or_create,
    star_handlers_registry,
)

from .routing.catalog import ModelConfigError


def command_aliases(routing, shortcuts):
    values = routing.get("command_aliases", [])
    if not isinstance(values, list):
        raise ModelConfigError("生图指令应为列表")
    aliases = set()
    for value in values:
        if not isinstance(value, str) or not re.fullmatch(r"[\w.-]{1,64}", value):
            raise ValueError("生图指令请勿填写前缀、空格或冒号")
        key = value.casefold()
        if (
            key in aliases
            or key in shortcuts
            or key
            in {
                "生图",
                "生图任务",
                "生图重发",
                "生图取消",
                "生图模型",
                "预设",
                "auto",
                "自动",
            }
        ):
            raise ValueError(f"生图指令重复或已占用：{value}")
        aliases.add(key)
    return aliases


def template_commands(presets, personas, occupied, enabled=None):
    """Keep explicit targets typed, even when a preset and persona share a name."""
    result = {}
    used = set(occupied)
    for kind, entries in (("preset", presets), ("persona", personas)):
        for name, template in entries.items():
            if not (template.shortcut_enabled if enabled is None else enabled):
                continue
            names = template.shortcut_commands or [name]
            for alias in command_aliases({"command_aliases": names}, used):
                result[alias] = (kind, name)
                used.add(alias)
    return result


def split_pixels(prompt):
    match = re.search(r"(?:^|\s)(\d{2,5})[xX×](\d{2,5})\s*$", prompt)
    if not match:
        return prompt, ""
    return prompt[: match.start()].rstrip(), f"{int(match[1])}x{int(match[2])}"


def split_choice(message, shortcut=""):
    head, *rest = message.strip().split(maxsplit=1)
    prompt = rest[0] if rest else ""
    parts = re.split("[:：]", head, maxsplit=1)
    choice = shortcut or (parts[1] if len(parts) > 1 else "")
    tokens = prompt.split(maxsplit=2)
    if tokens and tokens[0] == "--model":
        if choice or len(parts) > 1 or len(tokens) < 2:
            raise ValueError("请只指定一次模型，例如 /生图 --model anime 一只猫")
        return tokens[1], tokens[2] if len(tokens) > 2 else ""
    if len(parts) > 1 and not choice:
        raise ValueError("冒号后请紧跟模型别名或供应商/模型")
    return choice, prompt


def occupied_commands():
    return {
        name.casefold()
        for handler in star_handlers_registry.get_handlers_by_event_type(
            EventType.AdapterMessageEvent, only_activated=True
        )
        for item in handler.event_filters
        if isinstance(item, (CommandFilter, CommandGroupFilter))
        for name in item.get_complete_command_names()
    }


class ImageCommandFilter(CommandFilter):
    manager = None

    def filter(self, event, cfg):
        if not event.is_at_or_wake_command:
            return False
        text = event.get_message_str().strip()
        if not text:
            return False
        head = text.split(maxsplit=1)[0]
        if head in self.get_complete_command_names():
            return super().filter(event, cfg)
        compact = any(
            head.startswith((name + ":", name + "："))
            for name in self.get_complete_command_names()
        )
        shortcut = self.manager.shortcuts.get(head.casefold()) if self.manager else None
        root = re.split("[:：]", head, maxsplit=1)[0].casefold()
        custom = self.manager and root in self.manager.command_aliases
        template = self.manager.template_commands.get(root) if self.manager else None
        if not (compact or shortcut or custom or template):
            return False
        taken = occupied_commands()
        if head.casefold() in taken or ((custom or template) and root in taken):
            return False
        if not self.custom_filter_ok(event, cfg):
            return False
        event.set_extra("image_generation_template", template)
        event.set_extra("image_generation_shortcut", shortcut or "")
        event.set_extra("parsed_params", {})
        return True


def image_command(handler):
    md = get_handler_or_create(handler, EventType.AdapterMessageEvent)
    handler.image_filter = ImageCommandFilter("生图", handler_md=md)
    md.event_filters.append(handler.image_filter)
    return handler
