"""Resolve numeric QQ accounts and QQ Official OpenIDs across adapters."""

import hashlib
import re
from dataclasses import dataclass

from ..tasks.models import GenerationTaskCreationError

OFFICIAL = {"qq_official", "qq_official_webhook"}
# Known placeholder JPEGs returned with HTTP 200 by qqapp/100 and headimg_dl/640.
DEFAULT_IMAGES = {
    "20005763993af7e0ed37add100182e29c804d48f439befe320c3b817e25b2afa",
    "f4da77884bee3c5ce0306fc787c3fe4600ef6fe96a4aa5eba0c711d414c2dda7",
    "d3b86c828178ce7a598e86eb74c8dc1b1c3948f9cbd01aece8eeb3915a7dcc06",
}


def usable(image):
    return image and hashlib.sha256(image.data).hexdigest() not in DEFAULT_IMAGES


def field(obj, key):
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


@dataclass(frozen=True)
class AvatarReference:
    uid: str
    official: bool
    url: str = ""
    appid: str = ""

    @classmethod
    def resolve(cls, event, ref):
        platform = getattr(event, "get_platform_name", lambda: "")()
        sender = str(event.get_sender_id() or "")
        bot = str(event.get_self_id() or "")
        uid = ref.strip().removeprefix("@")
        if uid.lower() in ("sender", "self"):
            if platform not in OFFICIAL and platform not in (
                "aiocqhttp", "onebot", "onebot_v11", ""
            ):
                return cls("", False)
            uid = sender if uid.lower() == "sender" else bot
        elif uid.lower().startswith("qq:"):
            uid = uid[3:]
        if re.fullmatch(r"[1-9][0-9]{4,10}", uid):
            return cls(uid, False)

        if platform not in OFFICIAL or not re.fullmatch(r"[0-9A-Fa-f]{32}", uid):
            return cls("", False)

        adapter = field(field(event, "bot"), "platform")
        appid = str(field(adapter, "appid") or "")
        url = event.get_extra("sender_avatar") if uid == sender else ""
        raw = field(field(event, "message_obj"), "raw_message")
        for item in field(raw, "mentions") or []:
            if uid in (field(item, "id"), field(item, "member_openid")):
                url = url or field(item, "avatar")
                break
        return cls(uid, True, str(url or "").strip(), appid)

    async def fetch(self, processor):
        if self.official:
            if self.url.startswith(("https://", "http://")):
                image = await processor.download_image(self.url)
                if usable(image):
                    return image
            if re.fullmatch(r"[0-9]+", self.appid):
                url = f"https://q.qlogo.cn/qqapp/{self.appid}/{self.uid}/100"
                if url != self.url:
                    image = await processor.download_image(url)
                    if usable(image):
                        return image
        elif self.uid:
            data = await processor.get_avatar(self.uid)
            if data:
                image = processor.validate_image_data(data, log_source="avatar")
                if usable(image):
                    return image
        raise GenerationTaskCreationError(
            "invalid_reference_image",
            "未获取到可用头像，请检查 QQ 号或当前官机的 OpenID，或直接发送参考图",
        )
