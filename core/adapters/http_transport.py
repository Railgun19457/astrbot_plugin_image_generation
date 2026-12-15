"""Restricted transport for administrator-defined endpoints and untrusted images."""

from __future__ import annotations

import asyncio
import io
import ipaddress
import re
import socket
from urllib.parse import quote, urlsplit

import aiohttp
from PIL import Image
from yarl import URL

MAX_RESPONSE = 24 * 1024 * 1024
MAX_IMAGE = 16 * 1024 * 1024


class ProtocolError(ValueError):
    """Messages in this exception must not contain remote strings."""


def endpoint_url(base, endpoint, context):
    raw = (
        endpoint
        if endpoint.startswith(("http://", "https://"))
        else base.rstrip("/") + ("/" + endpoint.lstrip("/") if endpoint else "")
    )
    parts = urlsplit(raw)
    if (
        parts.scheme not in {"http", "https"}
        or not parts.hostname
        or "{" in parts.netloc
        or parts.username is not None
        or "\\" in raw
        or parts.fragment
    ):
        raise ProtocolError("接口地址无效，域名须固定")

    def substitute(match):
        value = context.get(match[1])
        if value is None or str(value) in (".", ".."):
            raise ProtocolError("URL 占位符缺失或无效")
        if any(
            segment in (".", "..")
            for segment in str(value).replace(chr(92), "/").split("/")
        ):
            raise ProtocolError("URL 占位符含非法路径段")
        return quote(str(value), safe="")

    url = re.sub(r"\{(\w+)\}", substitute, raw)
    if "{" in url or "}" in url or URL(url).origin() != URL(raw).origin():
        raise ProtocolError("接口地址占位符无效")
    return URL(url)


async def bounded_read(response, limit=MAX_RESPONSE):
    if (response.content_length or 0) > limit:
        raise ProtocolError("响应过大")
    body = bytearray()
    async for chunk in response.content.iter_chunked(65536):
        if len(body) + len(chunk) > limit:
            raise ProtocolError("响应过大")
        body.extend(chunk)
    return bytes(body)


def verify_image(data, mime=None):
    if len(data) > MAX_IMAGE:
        raise ProtocolError("图片过大")
    try:
        with Image.open(
            io.BytesIO(data), formats=["JPEG", "PNG", "WEBP", "GIF", "BMP", "AVIF"]
        ) as image:
            if image.width * image.height > 40000000 or (
                mime and mime != Image.MIME.get(image.format)
            ):
                raise ProtocolError("图片尺寸或 MIME 不匹配")
            image.verify()
        with Image.open(io.BytesIO(data)) as decoder:
            decoder.load()
    except (Image.DecompressionBombError, OSError, SyntaxError, KeyError) as exc:
        raise ProtocolError("无效图片") from exc
    return data


def public_ip(host):
    ip = ipaddress.ip_address(host)
    if (
        not ip.is_global
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or getattr(ip, "ipv4_mapped", None)
    ):
        raise ProtocolError("图片下载地址受限")


class PublicResolver(aiohttp.resolver.ThreadedResolver):
    async def resolve(self, host, port=0, family=socket.AF_INET):
        rows = await super().resolve(host, port, family)
        for row in rows:
            public_ip(row["host"])
        return rows


async def download(raw, base, headers, timeout):
    if re.search(r"(?:^|/|%2f)(?:\.|%2e){2}(?:/|%2f|$)", raw, flags=re.I):
        raise ProtocolError("图片地址含非法路径段")
    target = base.join(URL(raw))
    if (
        target.scheme not in {"http", "https"}
        or not target.host
        or target.user is not None
        or "\\" in raw
    ):
        raise ProtocolError("无效图片地址")
    same = target.origin() == base.origin()
    if not same and aiohttp.helpers.is_ip_address(target.raw_host):
        public_ip(target.raw_host)
    connector = aiohttp.TCPConnector(resolver=None if same else PublicResolver())
    async with aiohttp.ClientSession(
        connector=connector, cookie_jar=aiohttp.DummyCookieJar()
    ) as session:
        async with session.get(
            target,
            headers=headers if same else {},
            timeout=timeout,
            allow_redirects=False,
        ) as response:
            if response.status != 200 or not response.content_type.startswith("image/"):
                raise ProtocolError("下载图片失败或出现重定向")
            return await asyncio.to_thread(
                verify_image,
                await bounded_read(response, MAX_IMAGE),
                response.content_type,
            )
