"""Resolve avatar targets only from the current platform and message."""

from dataclasses import dataclass

from ..tasks.models import GenerationTaskCreationError


def field(obj, key):
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


@dataclass(frozen=True)
class AvatarReference:
    uid: str
    official: bool
    url: str = ""

    @classmethod
    def resolve(cls, event, ref):
        platform = getattr(event, "get_platform_name", lambda: "")()
        official = platform in ("qq_official", "qq_official_webhook")
        sender = str(event.get_sender_id() or "")
        bot = str(event.get_self_id() or "")
        uid = ref.strip().removeprefix("@")
        if uid.lower() == "sender":
            uid = sender
        elif uid.lower() == "self":
            uid = bot
        elif uid.lower().startswith("qq:"):
            uid = uid[3:]
        if not official:
            return cls(
                uid
                if platform in ("aiocqhttp", "onebot", "onebot_v11", "")
                and uid.isascii()
                and uid.isdigit()
                else "",
                False,
            )
        url = ""
        if uid and uid != bot:
            if uid == sender:
                url = event.get_extra("sender_avatar") or ""
            raw = field(field(event, "message_obj"), "raw_message")
            for item in field(raw, "mentions") or []:
                ids = {str(field(item, k) or "") for k in ("id", "member_openid")}
                if (
                    not field(item, "is_you")
                    and uid in ids
                    and not (bot and bot in ids)
                ):
                    url = url or field(item, "avatar") or ""
                    break
        return cls(uid, True, str(url))

    async def fetch(self, processor):
        image = None
        if self.official:
            if self.url.startswith(("https://", "http://")):
                image = await processor.download_image(self.url)
        elif self.uid:
            data = await processor.get_avatar(self.uid)
            if data:
                image = processor.validate_image_data(data, log_source="avatar")
        if not image:
            raise GenerationTaskCreationError(
                "invalid_reference_image",
                "未获取到该用户的头像，请直接发送图片作为参考",
            )
        return image
