"""One host command, one permission chain. AstrBot strips the wake prefix."""

import re

from astrbot.core.star.filter.command import CommandFilter
from astrbot.core.star.filter.command_group import CommandGroupFilter
from astrbot.core.star.register.star_handler import (
    EventType,
    get_handler_or_create,
    star_handlers_registry,
)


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
        for handler in star_handlers_registry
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
        if not (compact or shortcut) or head.casefold() in occupied_commands():
            return False
        if not self.custom_filter_ok(event, cfg):
            return False
        event.set_extra("image_generation_shortcut", shortcut or "")
        event.set_extra("parsed_params", {})
        return True


def image_command(handler):
    md = get_handler_or_create(handler, EventType.AdapterMessageEvent)
    handler.image_filter = ImageCommandFilter("生图", handler_md=md)
    md.event_filters.append(handler.image_filter)
    return handler
