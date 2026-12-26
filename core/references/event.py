"""Message and reply attachments in their original order."""

from __future__ import annotations

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from ..shared.logging import log_prefix, safe_log_error_body
from ..shared.types import ImageData
from ..tasks.models import GenerationTaskCreationError
from .avatar import AvatarReference

LOG = log_prefix("Reference")


def attachments(component):
    if isinstance(component, Comp.Image):
        yield "消息", component
    elif isinstance(component, Comp.Reply):
        for part in component.chain or []:
            if isinstance(part, Comp.Image):
                yield "引用", part


class EventReferencesMixin:
    def _message_body_leading_component(self, event: AstrMessageEvent):
        """Return the first non-reply, non-empty message component."""
        if not event.message_obj or not event.message_obj.message:
            return None

        for component in event.message_obj.message:
            if isinstance(component, Comp.Reply):
                continue
            if isinstance(component, Comp.Plain) and not component.text.strip():
                continue
            return component
        return None

    def _has_reply_from_bot(self, event: AstrMessageEvent, bot_self_id: str) -> bool:
        """Return whether the current event replies to a bot-sent message."""
        if not bot_self_id or not event.message_obj or not event.message_obj.message:
            return False

        for component in event.message_obj.message:
            if not isinstance(component, Comp.Reply):
                continue
            for value in (component.sender_id, component.qq):
                if value is not None and str(value).strip() == bot_self_id:
                    return True
        return False

    def _should_skip_leading_bot_at(
        self,
        event: AstrMessageEvent,
        bot_self_id: str,
    ) -> bool:
        """Return whether the leading bot mention is only the command trigger."""
        if not bot_self_id or self._has_reply_from_bot(event, bot_self_id):
            return False

        leading_component = self._message_body_leading_component(event)
        if not isinstance(leading_component, Comp.At):
            return False

        return str(leading_component.qq).strip() == bot_self_id

    def collect_direct_event_image_urls(self, event: AstrMessageEvent) -> list[str]:
        """The cache only accepts directly attached images from the sender."""
        components = getattr(event.message_obj, "message", None) or []
        urls = (
            str(c.url or c.file or "").strip()
            for c in components
            if isinstance(c, Comp.Image)
        )
        return list(dict.fromkeys(filter(None, urls)))

    async def _read_attachments(self, component, workspace_dir, required):
        results = []
        for label, part in attachments(component):
            url = part.url or part.file
            image = (
                await self.download_image(
                    url, workspace_dir=workspace_dir, trusted_source=True
                )
                if url
                else None
            )
            if image:
                results.append(image)
            elif required:
                raise GenerationTaskCreationError(
                    "invalid_reference_image", f"{label}图片读取失败，请重新发送"
                )
        return results

    async def fetch_message_images_from_event(
        self, event: AstrMessageEvent
    ) -> list[ImageData]:
        """An unreadable explicit edit target must not fall back to an older image."""
        workspace = self.workspace_dir_for_origin(
            getattr(event, "unified_msg_origin", None)
        )
        images = []
        for component in getattr(event.message_obj, "message", None) or []:
            images.extend(await self._read_attachments(component, workspace, True))
        return images

    async def fetch_images_from_event(
        self,
        event: AstrMessageEvent,
        avatar_user_ids: set[str] | None = None,
        *,
        required: bool = False,
    ) -> list[ImageData]:
        """Extract direct, replied, and mentioned-user images from an event."""
        images_data: list[ImageData] = []
        if avatar_user_ids is None:
            avatar_user_ids = set()

        if not event.message_obj or not event.message_obj.message:
            return images_data

        workspace_dir = self.workspace_dir_for_origin(
            getattr(event, "unified_msg_origin", None)
        )
        bot_self_id = str(event.get_self_id()) if hasattr(event, "get_self_id") else ""
        should_skip_leading_bot_at = self._should_skip_leading_bot_at(
            event,
            bot_self_id,
        )
        leading_bot_at_skipped = False

        for component in event.message_obj.message:
            try:
                if isinstance(component, (Comp.Image, Comp.Reply)):
                    images_data.extend(
                        await self._read_attachments(component, workspace_dir, required)
                    )
                elif isinstance(component, Comp.At) and getattr(
                    component, "qq", None
                ) not in (None, "all"):
                    uid = str(component.qq).strip()
                    if (
                        should_skip_leading_bot_at
                        and not leading_bot_at_skipped
                        and uid == bot_self_id
                    ):
                        leading_bot_at_skipped = True
                        continue
                    if uid in avatar_user_ids:
                        continue
                    avatar_user_ids.add(uid)

                    images_data.append(
                        await AvatarReference.resolve(event, uid).fetch(self)
                    )
            except GenerationTaskCreationError:
                raise
            except Exception as e:
                logger.exception(
                    f"{LOG} 提取消息组件图片失败: {safe_log_error_body(e)}",
                )
                if required or isinstance(component, Comp.At):
                    raise GenerationTaskCreationError(
                        "invalid_reference_image", "参考图获取失败，请重新发送"
                    ) from e
                continue
        return images_data
