"""One host command, one permission chain. AstrBot strips the wake prefix."""

import re

from astrbot.core.star.filter.command import CommandFilter
from astrbot.core.star.filter.command_group import CommandGroupFilter
from astrbot.core.star.register.star_handler import (
    EventType,
    get_handler_or_create,
    star_handlers_registry,
)

from .commands.parser import defaults

TARGETS = {"生图", "生图任务", "生图取消", "生图模型", "预设"}


def compile_shortcuts(rows, index, *, check_host=False):
    if not isinstance(rows, list):
        raise ValueError("快捷指令应为列表")
    taken = TARGETS | (occupied_commands() if check_host else set())
    result = {}
    for item in rows:
        if not isinstance(item, dict) or item.get("target") not in TARGETS:
            raise ValueError("快捷指令目标无效")
        aliases = item.get("aliases")
        if not isinstance(aliases, list) or not aliases:
            raise ValueError("请填写快捷指令名称")
        enabled = item.get("enabled", True)
        if not isinstance(enabled, bool) or not isinstance(
            item.get("description", ""), str
        ):
            raise ValueError("快捷指令开关或说明无效")
        target = item["target"]
        args = item.get("args", "")
        if (
            not isinstance(args, str)
            or (target == "生图" and args)
            or (target != "生图" and item.get("parameters"))
        ):
            raise ValueError("快捷指令参数与目标不符")
        params = defaults(item.get("parameters", {}), index)
        for alias in aliases:
            if not isinstance(alias, str) or not re.fullmatch(r"[\w.-]{1,64}", alias):
                raise ValueError("快捷指令名称不能含空格、前缀或冒号")
            key = alias.casefold()
            if key in taken:
                raise ValueError(f"快捷指令重复或已被占用：{alias}")
            taken.add(key)
            if enabled:
                result[key] = (target, params, args.strip())
    return result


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
        alias = head.casefold()
        command = self.manager.shortcuts.get(alias) if self.manager else None
        if not command or command[0] != self.target or alias in occupied_commands():
            return False
        if not self.custom_filter_ok(event, cfg):
            return False
        target, params, args = command
        tail = text[len(head) :].strip()
        parsed = {}
        if target == "生图":
            event.set_extra("image_generation_shortcut", params)
        elif target in ("生图任务", "生图取消"):
            parsed["task_id"] = tail or args
        else:
            event.set_extra(
                "image_generation_args", " ".join(filter(None, (args, tail)))
            )
        event.set_extra("parsed_params", parsed)
        return True


def image_command(target):
    def register(handler):
        md = get_handler_or_create(handler, EventType.AdapterMessageEvent)
        handler.image_filter = ImageCommandFilter(target, handler_md=md)
        handler.image_filter.target = target
        md.event_filters.append(handler.image_filter)
        return handler

    return register
