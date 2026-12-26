from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest
from astrbot_plugin_image_generation.core.references.avatar import AvatarReference
from astrbot_plugin_image_generation.core.tasks.models import (
    GenerationTaskCreationError,
)


@pytest.mark.asyncio
@pytest.mark.parametrize("platform", ["qq_official", "qq_official_webhook"])
async def test_official(platform):
    event = MagicMock()
    event.get_platform_name.return_value = platform
    event.get_sender_id.return_value = "Sender"
    event.get_self_id.return_value = "Bot"
    event.get_extra.return_value = "https://example.org/sender"
    event.message_obj.raw_message.mentions = [
        NS(member_openid="OtherA", avatar="https://example.org/avatar"),
        dict(id="Me", is_you=True, avatar="ignored"),
    ]
    assert AvatarReference.resolve(event, "sender").url.endswith("/sender")
    assert AvatarReference.resolve(event, "@OtherA").url.endswith("/avatar")
    for uid in ["othera", "Bot", "Me", "123"]:
        with pytest.raises(GenerationTaskCreationError):
            await AvatarReference.resolve(event, uid).fetch(None)
    event.get_platform_name.return_value = "aiocqhttp"
    assert AvatarReference.resolve(event, "qq:123").uid == "123"


@pytest.mark.asyncio
async def test_template_cannot_hide_missing_edit_target(plugin, monkeypatch):
    from unittest.mock import AsyncMock

    import astrbot.api.message_components as Comp
    from astrbot_plugin_image_generation.core.references.collector import (
        collect_command_reference_images,
    )
    from astrbot_plugin_image_generation.core.shared.types import ImageData

    event = MagicMock(unified_msg_origin="qq:GroupMessage:room")
    event.get_platform_name.return_value = "qq_official"
    event.get_self_id.return_value = "bot"
    event.get_sender_id.return_value = "member"
    event.message_obj.message = [
        Comp.At(qq="bot"),
        Comp.Image(file="", url="https://example.org/not-found"),
    ]
    processor = plugin.image_processor
    monkeypatch.setattr(
        processor,
        "download_image",
        AsyncMock(side_effect=[ImageData(data=b"img", mime_type="image/png"), None]),
    )
    with pytest.raises(GenerationTaskCreationError, match="消息图片"):
        await collect_command_reference_images(
            processor, event, [("template", "a.png")], task_id="id", required=True
        )
    event.message_obj.message = [Comp.At(qq="bot")]
    assert (
        await collect_command_reference_images(processor, event, [], task_id="id") == []
    )
