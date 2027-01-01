"""One host command, one permission chain. AstrBot strips the wake prefix."""

import re

from astrbot.core.star.filter.command import CommandFilter
from astrbot.core.star.filter.command_group import CommandGroupFilter
from astrbot.core.star.register.star_handler import (
    EventType,
    get_handler_or_create,
    star_handlers_registry,
)
from astrbot.core.star.star import star_map

from .commands.parser import ParsedCommand, defaults


class ShortcutError(ValueError):
    """Configuration error displayed in the shortcut editor."""


TARGETS = {"生图", "生图任务", "生图取消", "生图模型", "预设"}


def compile_shortcuts(rows, index, *, check_host=False):
    if not isinstance(rows, list):
        raise ShortcutError("快捷指令应为列表")
    taken = set(TARGETS)
    host = command_owners() if check_host else {}
    result = {}
    for item in rows:
        if not isinstance(item, dict) or item.get("target") not in TARGETS:
            raise ShortcutError("快捷指令目标无效")
        aliases = item.get("aliases")
        if not isinstance(aliases, list) or not aliases:
            raise ShortcutError("请填写快捷指令名称")
        enabled = item.get("enabled", True)
        if not isinstance(enabled, bool) or not isinstance(
            item.get("description", ""), str
        ):
            raise ShortcutError("快捷指令开关或说明无效")
        target = item["target"]
        args = item.get("args", "")
        if (
            not isinstance(args, str)
            or (target == "生图" and args)
            or (target != "生图" and item.get("parameters"))
        ):
            raise ShortcutError("快捷指令参数与目标不符")
        params = defaults(item.get("parameters", {}), index)
        for alias in aliases:
            if not isinstance(alias, str) or not re.fullmatch(r"[\w.-]{1,64}", alias):
                raise ShortcutError("快捷指令名称不能含空格、前缀或冒号")
            key = alias.casefold()
            if not enabled:
                continue
            if key in host:
                raise ShortcutError(f"快捷指令 /{alias} 已被插件「{host[key]}」占用")
            if key in taken:
                raise ShortcutError(f"快捷指令重复或已被占用：{alias}")
            taken.add(key)
            result[key] = (target, params, args.strip())
    return result


def _auto_targets(settings, catalog, presets, personas):
    flags = settings.get("auto_shortcuts", {})
    templates = settings.get("prompt_templates", {})
    for kind, key, entries, label in (
        ("presets", "preset_templates", presets, "预设"),
        ("personas", "personas", personas, "人设"),
    ):
        if flags.get(kind) is not True:
            continue
        for row in templates.get(key, []):
            name = str(row.get("name") or "").strip()
            if name in entries:
                yield label, name, row, ParsedCommand(**{kind: (name,)})
    if flags.get("models") is not True:
        return
    models = {key.casefold(): row for key, row in settings.get("models", {}).items()}
    seen = set()
    for profile in catalog.values():
        name = profile["logical_id"]
        key = name.casefold()
        if key in seen or not profile["enabled"] or profile.get("_unavailable"):
            continue
        seen.add(key)
        row = models.get(key, {})
        yield "模型", name, row, ParsedCommand(model=name)


def _target(command):
    target, params, _ = command
    if target != "生图":
        return "/" + target
    return (
        " + ".join(
            f"{kind}「{name}」"
            for kind, names in (
                ("模型", [params.model]),
                ("预设", params.presets),
                ("人设", params.personas),
            )
            for name in names
            if name
        )
        or "/生图"
    )


def add_auto_shortcuts(commands, settings, catalog, presets, personas, *, rows=None):
    """Build runtime shortcuts only. Never choose a winner by list order."""
    flags = settings.get("auto_shortcuts", {})
    if not isinstance(flags, dict) or any(
        not isinstance(value, bool) for value in flags.values()
    ):
        raise ShortcutError("自动快捷指令开关格式无效")
    if not any(flags.values()):
        return []
    reserved = TARGETS | {"auto", "自动"}
    if rows is None:
        rows = []
    warnings = []
    candidates = {}
    host = command_owners()
    for label, name, row, params in _auto_targets(settings, catalog, presets, personas):
        options = row.get("auto_shortcut", {})
        if not isinstance(options, dict) or not isinstance(
            options.get("excluded", False), bool
        ):
            raise ShortcutError(f"{label}「{name}」的自动指令设置无效")
        aliases = options.get("aliases", [])
        if not isinstance(aliases, list) or not all(
            isinstance(a, str) for a in aliases
        ):
            raise ShortcutError(f"{label}「{name}」的自动指令别名须为文本列表")
        fallback = row.get("display_name") if label == "模型" else name
        model_aliases = (row.get("aliases") or []) if label == "模型" else []
        if not isinstance(model_aliases, list) or not all(
            isinstance(a, str) for a in model_aliases
        ):
            raise ShortcutError(f"模型「{name}」的别名须为文本列表")
        source = f"{label}「{name}」"
        report = {
            "kind": label,
            "name": name,
            "default": fallback or name,
            "model_aliases": model_aliases,
            "active": [],
            "manual": [],
            "skipped": [],
            "excluded": bool(options.get("excluded")),
        }
        rows.append(report)
        if report["excluded"]:
            continue
        seen = set()
        for alias in [*(aliases or [fallback or name]), *model_aliases]:
            alias = alias.strip()
            key = alias.casefold()
            if key in seen:
                continue
            seen.add(key)
            if not re.fullmatch(r"[\w.-]{1,64}", alias):
                reason = "格式无效，请填写别名"
            elif key in host:
                reason = f"已被插件「{host[key]}」占用"
            elif key in commands:
                manual = commands[key]
                other = manual[1]
                if (
                    manual[0] == "生图"
                    and other.model.casefold() == params.model.casefold()
                    and other.presets == params.presets
                    and other.personas == params.personas
                ):
                    report["manual"].append(alias)
                    continue
                reason = f"手动指令已指向{_target(manual)}"
            elif key in reserved:
                reason = "属于保留指令"
            else:
                candidates.setdefault(key, {})[source] = (params, report, alias)
                continue
            report["skipped"].append(alias)
            warnings.append(f"{source}：/{alias} {reason}")
    for key, matches in candidates.items():
        if len(matches) > 1:
            warnings.append(f"/{key} 重名：{'、'.join(matches)}，请设置不同别名")
            for _, report, alias in matches.values():
                report["skipped"].append(alias)
        else:
            params, report, alias = next(iter(matches.values()))
            commands[key] = ("生图", params, "")
            report["active"].append(alias)
    return warnings


def _host_commands():
    for handler in star_handlers_registry.get_handlers_by_event_type(
        EventType.AdapterMessageEvent, only_activated=True
    ):
        for item in handler.event_filters:
            if isinstance(item, (CommandFilter, CommandGroupFilter)):
                for name in item.get_complete_command_names():
                    yield name.casefold(), handler.handler_module_path


def command_owners():
    owners = {}
    for key, path in _host_commands():
        plugin = star_map.get(path)
        owner = (
            getattr(plugin, "display_name", None)
            or getattr(plugin, "name", None)
            or path
        )
        owners.setdefault(key, set()).add(owner)
    return {key: "、".join(sorted(names)) for key, names in owners.items()}


def occupied_commands():
    return {key for key, _ in _host_commands()}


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
