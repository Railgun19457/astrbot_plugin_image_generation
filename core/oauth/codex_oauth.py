"""Standalone OpenAI Codex OAuth PKCE authorization, token refresh, and model discovery."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import secrets
import time
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

import aiohttp
from astrbot.api import logger

from ..shared.logging import log_prefix, safe_log_error_body, safe_log_text

LOG = log_prefix("CodexOAuth")

OPENAI_OAUTH_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
OPENAI_OAUTH_AUTHORIZE_URL = "https://auth.openai.com/oauth/authorize"
OPENAI_OAUTH_TOKEN_URL = "https://auth.openai.com/oauth/token"
OPENAI_OAUTH_REDIRECT_URI = "http://localhost:1455/auth/callback"
OPENAI_OAUTH_SCOPE = "openid profile email offline_access"
OPENAI_OAUTH_ACCOUNT_CLAIM_PATH = "https://api.openai.com/auth"
OPENAI_OAUTH_TIMEOUT = 25.0

CODEX_DEFAULT_BASE_URL = "https://chatgpt.com/backend-api/codex"
CODEX_CLIENT_VERSION = "0.171.0"
DEFAULT_AUTH_PROFILE = "default"
PENDING_FLOW_TTL_SECONDS = 900.0
TOKEN_REFRESH_SKEW_SECONDS = 120.0
MAX_CATALOG_BYTES = 4 * 1024 * 1024

KNOWN_GPT_IMAGE_MODELS: tuple[str, ...] = (
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-flare",
    "gpt-image-2.5-sunburst",
    "gpt-image-2.5-flare",
    "gpt-image-2",
)
_MODEL_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_SAFE_PROFILE_RE = re.compile(r"[^0-9A-Za-z_\-]+")


def normalize_auth_profile(raw: str | None) -> str:
    """Normalize an OAuth profile key to a safe non-empty identifier."""
    cleaned = _SAFE_PROFILE_RE.sub("_", str(raw or "").strip()).strip("_")
    return cleaned[:64] or DEFAULT_AUTH_PROFILE


def create_pkce_flow() -> dict[str, str]:
    """Generate PKCE S256 state, verifier, challenge, and authorize URL."""
    state = secrets.token_hex(16)
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest())
        .decode()
        .rstrip("=")
    )
    return {
        "state": state,
        "verifier": verifier,
        "challenge": challenge,
        "authorize_url": build_authorize_url(state, challenge),
    }


def build_authorize_url(state: str, challenge: str) -> str:
    """Build the OpenAI OAuth2 PKCE authorization URL for Codex login."""
    query = urlencode(
        {
            "response_type": "code",
            "client_id": OPENAI_OAUTH_CLIENT_ID,
            "redirect_uri": OPENAI_OAUTH_REDIRECT_URI,
            "scope": OPENAI_OAUTH_SCOPE,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": state,
            "id_token_add_organizations": "true",
            "codex_cli_simplified_flow": "true",
            "originator": "codex_cli_rs",
        }
    )
    return f"{OPENAI_OAUTH_AUTHORIZE_URL}?{query}"


def decode_jwt_claims(token: str) -> dict[str, Any]:
    """Decode the payload claims of a JWT without verifying signature."""
    parts = str(token or "").split(".")
    if len(parts) < 2:
        return {}
    payload = parts[1]
    padding = "=" * (-len(payload) % 4)
    try:
        decoded = base64.urlsafe_b64decode(payload + padding)
        obj = json.loads(decoded.decode("utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def extract_email_from_jwt(token: str) -> str:
    """Extract user email from JWT claims if present."""
    claims = decode_jwt_claims(token)
    email = claims.get("email")
    if isinstance(email, str) and email.strip():
        return email.strip()
    profile = claims.get("https://api.openai.com/profile")
    if isinstance(profile, dict):
        nested = profile.get("email")
        if isinstance(nested, str) and nested.strip():
            return nested.strip()
    return ""


def extract_account_id_from_jwt(token: str) -> str:
    """Extract `chatgpt_account_id` from OpenAI OAuth JWT claims."""
    claims = decode_jwt_claims(token)
    auth_claims = claims.get(OPENAI_OAUTH_ACCOUNT_CLAIM_PATH)
    if isinstance(auth_claims, dict):
        account_id = auth_claims.get("chatgpt_account_id")
        if isinstance(account_id, str) and account_id.strip():
            return account_id.strip()
    return ""


def extract_residency_from_jwt(token: str) -> str:
    """Extract optional Codex data/compute residency claim from access token."""
    claims = decode_jwt_claims(token)
    auth_claims = claims.get(OPENAI_OAUTH_ACCOUNT_CLAIM_PATH)
    if isinstance(auth_claims, dict):
        residency = str(
            auth_claims.get("chatgpt_data_residency")
            or auth_claims.get("chatgpt_compute_residency")
            or ""
        ).strip()
        if residency:
            return residency
    return str(
        claims.get("chatgpt_data_residency")
        or claims.get("chatgpt_compute_residency")
        or ""
    ).strip()


def extract_exp_from_jwt(token: str) -> str:
    """Extract ISO-8601 UTC expiration timestamp from JWT `exp` claim."""
    claims = decode_jwt_claims(token)
    exp = claims.get("exp")
    if isinstance(exp, int | float) and exp > 0:
        return datetime.fromtimestamp(float(exp), timezone.utc).isoformat()
    return ""


def _normalize_expires_at(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, int | float) and not isinstance(value, bool):
        with suppress(Exception):
            return datetime.fromtimestamp(float(value), timezone.utc).isoformat()
        return ""
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return ""
        if stripped.endswith("Z"):
            stripped = stripped[:-1] + "+00:00"
        with suppress(ValueError):
            dt = datetime.fromisoformat(stripped)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).isoformat()
    return ""


def _parse_iso_datetime(value: str) -> datetime | None:
    stripped = str(value or "").strip()
    if not stripped:
        return None
    if stripped.endswith("Z"):
        stripped = stripped[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(stripped)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def mask_account_id(account_id: str) -> str:
    """Mask an account ID for safe UI display and logging."""
    value = str(account_id or "").strip()
    if not value:
        return ""
    if len(value) <= 8:
        return f"{value[:2]}***{value[-2:]}"
    return f"{value[:4]}***{value[-4:]}"


def parse_authorization_input(raw: str) -> tuple[str, str]:
    """Parse `(code, state)` from a callback URL, `code#state`, or query string."""
    value = str(raw or "").strip()
    if not value:
        raise ValueError("授权输入不能为空")

    if "code=" in value:
        parsed = urlparse(value)
        query = parse_qs(parsed.query if parsed.query else value)
        code = str(query.get("code", [""])[0] or "").strip()
        state = str(query.get("state", [""])[0] or "").strip()
        if not code:
            raise ValueError("回调地址中缺少 code 参数")
        return code, state

    if "#" in value:
        code, state = value.split("#", 1)
        code = code.strip()
        state = state.strip()
        if not code:
            raise ValueError("授权码不能为空")
        return code, state

    return value, ""


def parse_auth_json(raw: str) -> dict[str, Any]:
    """Parse Codex CLI `auth.json` or flat token JSON into normalized credentials."""
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON 凭据格式错误: {exc.msg}") from None

    if not isinstance(data, dict):
        raise ValueError("JSON 凭据必须是对象")

    tokens = data.get("tokens") if isinstance(data.get("tokens"), dict) else data
    access_token = str(
        tokens.get("access_token") or data.get("oauth_access_token") or ""
    ).strip()
    refresh_token = str(
        tokens.get("refresh_token") or data.get("oauth_refresh_token") or ""
    ).strip()
    id_token = str(tokens.get("id_token") or data.get("id_token") or "").strip()

    if not access_token and not refresh_token:
        raise ValueError("JSON 凭据中缺少 access_token 或 refresh_token")

    account_id = (
        str(
            tokens.get("account_id")
            or data.get("account_id")
            or data.get("oauth_account_id")
            or ""
        ).strip()
        or extract_account_id_from_jwt(access_token)
        or extract_account_id_from_jwt(id_token)
    )
    email = (
        str(tokens.get("email") or data.get("email") or "").strip()
        or extract_email_from_jwt(access_token)
        or extract_email_from_jwt(id_token)
    )
    expires_at = (
        _normalize_expires_at(
            tokens.get("expires_at") or data.get("expires_at") or data.get("oauth_expires_at")
        )
        or extract_exp_from_jwt(access_token)
    )

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_at": expires_at,
        "email": email,
        "account_id": account_id,
    }


def build_codex_backend_headers(
    access_token: str,
    account_id: str,
    *,
    accept: str = "text/event-stream",
) -> dict[str, str]:
    """Build standard headers expected by the Codex OAuth Responses backend."""
    headers = {
        "Authorization": f"Bearer {access_token}",
        "chatgpt-account-id": account_id,
        "OpenAI-Beta": "responses=experimental",
        "originator": "codex_cli_rs",
        "version": CODEX_CLIENT_VERSION,
        "User-Agent": f"codex_cli_rs/{CODEX_CLIENT_VERSION}",
        "Content-Type": "application/json",
        "Accept": accept,
    }
    residency = extract_residency_from_jwt(access_token)
    if residency:
        headers["x-openai-internal-codex-residency"] = residency
    return headers


async def _request_oauth_token(
    payload: dict[str, str],
    *,
    proxy: str | None = None,
    timeout_seconds: float = OPENAI_OAUTH_TIMEOUT,
) -> dict[str, Any]:
    """Submit an OAuth2 token exchange or refresh request using `aiohttp`."""
    timeout = aiohttp.ClientTimeout(total=timeout_seconds)
    headers = {
        "Accept": "application/json",
        "Content-Type": "application/x-www-form-urlencoded",
    }
    proxy_url = str(proxy or "").strip() or None
    async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as session:
        async with session.post(
            OPENAI_OAUTH_TOKEN_URL,
            data=payload,
            headers=headers,
            proxy=proxy_url,
        ) as resp:
            text = await resp.text()
            try:
                data = json.loads(text) if text else {}
            except json.JSONDecodeError:
                data = {}
            if not 200 <= resp.status < 300:
                detail = ""
                if isinstance(data, dict):
                    detail = str(
                        data.get("error_description")
                        or data.get("error")
                        or data.get("message")
                        or ""
                    ).strip()
                if not detail:
                    detail = safe_log_error_body(text, 160)
                raise ValueError(
                    f"OAuth 令牌请求失败 (HTTP {resp.status})"
                    + (f": {detail}" if detail else "")
                )

    if not isinstance(data, dict):
        raise ValueError("OAuth 令牌接口返回格式异常")

    access_token = str(data.get("access_token") or "").strip()
    refresh_token = str(data.get("refresh_token") or "").strip()
    id_token = str(data.get("id_token") or "").strip()
    try:
        expires_in = int(data.get("expires_in") or 0)
    except (TypeError, ValueError):
        expires_in = 0

    if not access_token:
        raise ValueError("OAuth 响应缺少 access_token")

    if expires_in > 0:
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=expires_in)
        ).isoformat()
    else:
        expires_at = extract_exp_from_jwt(access_token)

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_at": expires_at,
        "email": extract_email_from_jwt(access_token) or extract_email_from_jwt(id_token),
        "account_id": extract_account_id_from_jwt(access_token)
        or extract_account_id_from_jwt(id_token),
    }


async def exchange_authorization_code(
    code: str,
    verifier: str,
    *,
    proxy: str | None = None,
) -> dict[str, Any]:
    """Exchange an OAuth2 authorization code and PKCE verifier for tokens."""
    return await _request_oauth_token(
        {
            "grant_type": "authorization_code",
            "client_id": OPENAI_OAUTH_CLIENT_ID,
            "code": code.strip(),
            "code_verifier": verifier.strip(),
            "redirect_uri": OPENAI_OAUTH_REDIRECT_URI,
        },
        proxy=proxy,
    )


async def refresh_access_token(
    refresh_token: str,
    *,
    proxy: str | None = None,
) -> dict[str, Any]:
    """Refresh an expired OpenAI Codex OAuth access token."""
    return await _request_oauth_token(
        {
            "grant_type": "refresh_token",
            "client_id": OPENAI_OAUTH_CLIENT_ID,
            "refresh_token": refresh_token.strip(),
        },
        proxy=proxy,
    )


@dataclass
class CodexOAuthCredentials:
    """Stored OAuth credentials and discovered account metadata for one profile."""

    profile: str
    access_token: str = ""
    refresh_token: str = ""
    expires_at: str = ""
    email: str = ""
    account_id: str = ""
    default_controller_model: str = ""
    discovered_models: list[str] = field(default_factory=list)
    updated_at: str = ""

    def is_expired(self, *, skew_seconds: float = TOKEN_REFRESH_SKEW_SECONDS) -> bool:
        if not self.access_token:
            return True
        dt = _parse_iso_datetime(self.expires_at)
        if dt is None:
            return False
        return datetime.now(timezone.utc) + timedelta(seconds=skew_seconds) >= dt

    def to_status_dict(self) -> dict[str, Any]:
        """Return safe non-secret authorization metadata for WebUI and logs."""
        authorized = bool(self.access_token or self.refresh_token)
        return {
            "authorized": authorized,
            "profile": self.profile,
            "email": self.email,
            "account_id_masked": mask_account_id(self.account_id),
            "has_account_id": bool(self.account_id),
            "expires_at": self.expires_at,
            "expired": self.is_expired(skew_seconds=0.0) if authorized else False,
            "has_refresh_token": bool(self.refresh_token),
            "default_controller_model": self.default_controller_model,
            "discovered_models": list(self.discovered_models),
            "updated_at": self.updated_at,
        }


class CodexOAuthStore:
    """Persist and refresh standalone Codex OAuth credentials per auth profile."""

    def __init__(self, credentials_file: Path):
        self.credentials_file = Path(credentials_file)
        self._pending_flows: dict[str, dict[str, Any]] = {}
        self._profile_locks: dict[str, asyncio.Lock] = {}
        self._profiles: dict[str, CodexOAuthCredentials] = {}
        self._load()

    def _lock_for(self, profile: str) -> asyncio.Lock:
        lock = self._profile_locks.get(profile)
        if lock is None:
            lock = asyncio.Lock()
            self._profile_locks[profile] = lock
        return lock

    def _load(self) -> None:
        if not self.credentials_file.is_file():
            return
        try:
            raw = json.loads(self.credentials_file.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                f"{LOG} 读取 Codex OAuth 凭据文件失败，将按未授权状态初始化: "
                f"{safe_log_error_body(exc, 160)}"
            )
            return

        profiles_raw = raw.get("profiles") if isinstance(raw, dict) else None
        if not isinstance(profiles_raw, dict):
            return

        loaded: dict[str, CodexOAuthCredentials] = {}
        for key, item in profiles_raw.items():
            if not isinstance(item, dict):
                continue
            profile = normalize_auth_profile(key)
            discovered = [
                str(m).strip()
                for m in (item.get("discovered_models") or [])
                if str(m).strip()
            ]
            loaded[profile] = CodexOAuthCredentials(
                profile=profile,
                access_token=str(item.get("access_token") or "").strip(),
                refresh_token=str(item.get("refresh_token") or "").strip(),
                expires_at=str(item.get("expires_at") or "").strip(),
                email=str(item.get("email") or "").strip(),
                account_id=str(item.get("account_id") or "").strip(),
                default_controller_model=str(
                    item.get("default_controller_model") or ""
                ).strip(),
                discovered_models=discovered,
                updated_at=str(item.get("updated_at") or "").strip(),
            )
        self._profiles = loaded

    def _save(self) -> None:
        self.credentials_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "profiles": {
                profile: {
                    "access_token": creds.access_token,
                    "refresh_token": creds.refresh_token,
                    "expires_at": creds.expires_at,
                    "email": creds.email,
                    "account_id": creds.account_id,
                    "default_controller_model": creds.default_controller_model,
                    "discovered_models": list(creds.discovered_models),
                    "updated_at": creds.updated_at,
                }
                for profile, creds in self._profiles.items()
            },
        }
        tmp_path = self.credentials_file.with_suffix(".tmp")
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        with suppress(OSError):
            os.chmod(tmp_path, 0o600)
        os.replace(tmp_path, self.credentials_file)
        with suppress(OSError):
            os.chmod(self.credentials_file, 0o600)

    def _prune_pending_flows(self) -> None:
        now = time.monotonic()
        expired = [
            state
            for state, info in self._pending_flows.items()
            if now - float(info.get("created_at", 0.0)) > PENDING_FLOW_TTL_SECONDS
        ]
        for state in expired:
            self._pending_flows.pop(state, None)

    def get_status(self, profile: str | None = None) -> dict[str, Any]:
        """Return safe non-secret authorization status for one profile."""
        key = normalize_auth_profile(profile)
        creds = self._profiles.get(key)
        if creds is None:
            return CodexOAuthCredentials(profile=key).to_status_dict()
        return creds.to_status_dict()

    def start_flow(self, profile: str | None = None) -> dict[str, str]:
        """Start a PKCE authorization flow and return the login URL."""
        self._prune_pending_flows()
        key = normalize_auth_profile(profile)
        flow = create_pkce_flow()
        self._pending_flows[flow["state"]] = {
            "verifier": flow["verifier"],
            "profile": key,
            "created_at": time.monotonic(),
        }
        logger.info(f"{LOG} 已创建 Codex OAuth 授权流程 (profile={key})")
        return {
            "profile": key,
            "state": flow["state"],
            "authorize_url": flow["authorize_url"],
        }

    async def complete_flow(
        self,
        raw_input: str,
        *,
        profile: str | None = None,
        proxy: str | None = None,
    ) -> dict[str, Any]:
        """Complete authorization from callback URL, `code#state`, or `auth.json`."""
        self._prune_pending_flows()
        key = normalize_auth_profile(profile)
        stripped = str(raw_input or "").strip()
        if not stripped:
            raise ValueError("请粘贴授权后的回调地址、code#state 或 auth.json 内容")

        if stripped.startswith("{"):
            parsed_data = parse_auth_json(stripped)
            token_data = dict(parsed_data)
            if not parsed_data.get("access_token") and parsed_data.get("refresh_token"):
                refreshed = await refresh_access_token(
                    parsed_data["refresh_token"],
                    proxy=proxy,
                )
                token_data = {
                    "access_token": refreshed.get("access_token") or "",
                    "refresh_token": refreshed.get("refresh_token")
                    or parsed_data.get("refresh_token")
                    or "",
                    "expires_at": refreshed.get("expires_at")
                    or parsed_data.get("expires_at")
                    or "",
                    "email": refreshed.get("email") or parsed_data.get("email") or "",
                    "account_id": refreshed.get("account_id")
                    or parsed_data.get("account_id")
                    or "",
                }
        else:
            code, state = parse_authorization_input(stripped)
            pending = self._pop_pending_flow(key, state)
            token_data = await exchange_authorization_code(
                code,
                pending["verifier"],
                proxy=proxy,
            )

        now_iso = datetime.now(timezone.utc).isoformat()
        existing = self._profiles.get(key)
        incoming_account_id = str(token_data.get("account_id") or "").strip()
        same_account = bool(
            existing
            and existing.account_id
            and incoming_account_id
            and existing.account_id == incoming_account_id
        )
        creds = CodexOAuthCredentials(
            profile=key,
            access_token=token_data.get("access_token", ""),
            refresh_token=token_data.get("refresh_token")
            or (existing.refresh_token if same_account else ""),
            expires_at=token_data.get("expires_at", ""),
            email=token_data.get("email") or (existing.email if same_account else ""),
            account_id=incoming_account_id,
            default_controller_model=(
                existing.default_controller_model if same_account else ""
            ),
            discovered_models=(
                list(existing.discovered_models) if same_account else []
            ),
            updated_at=now_iso,
        )
        if not creds.account_id:
            raise ValueError(
                "授权成功但未能从令牌中解析 chatgpt_account_id，请确认使用 OpenAI/ChatGPT 账号完成登录"
            )

        async with self._lock_for(key):
            self._profiles[key] = creds
            self._save()

        logger.info(
            f"{LOG} Codex OAuth 授权成功 (profile={key}, account={mask_account_id(creds.account_id)})"
        )

        # Best-effort catalog fetch so default controller model is immediately ready.
        with suppress(Exception):
            await self.fetch_models(
                key,
                proxy=proxy,
            )

        return self.get_status(key)

    def _pop_pending_flow(self, profile: str, state: str) -> dict[str, Any]:
        if state:
            pending = self._pending_flows.get(state)
            if pending is None:
                raise ValueError(
                    "授权流程不存在、已过期或 state 不匹配，请重新点击「获取授权链接」"
                )
            if pending.get("profile") != profile:
                raise ValueError("回调 state 与当前配置档不匹配，请重新获取授权链接")
            self._pending_flows.pop(state, None)
            return pending

        matching = [
            (st, info)
            for st, info in self._pending_flows.items()
            if info.get("profile") == profile
        ]
        if not matching:
            raise ValueError("请先点击「获取授权链接」生成登录地址，再粘贴回调内容")
        if len(matching) > 1:
            raise ValueError("存在多个未完成的授权流程，请粘贴包含 state 的完整回调地址")
        st, info = matching[0]
        self._pending_flows.pop(st, None)
        return info

    async def get_valid_credentials(
        self,
        profile: str | None = None,
        *,
        proxy: str | None = None,
        force_refresh: bool = False,
    ) -> CodexOAuthCredentials:
        """Return valid credentials for `profile`, refreshing automatically if needed."""
        key = normalize_auth_profile(profile)
        async with self._lock_for(key):
            creds = self._profiles.get(key)
            if creds is None or not (creds.access_token or creds.refresh_token):
                raise ValueError(
                    "当前 Codex OAuth 供应商尚未授权，请在通用生图控制台点击「获取授权链接」完成登录"
                )

            if not force_refresh and not creds.is_expired():
                if not creds.account_id:
                    raise ValueError(
                        "当前 Codex OAuth 凭据缺少 chatgpt_account_id，请重新授权"
                    )
                return creds

            if not creds.refresh_token:
                raise ValueError(
                    "当前 Codex OAuth 访问令牌已过期且无刷新令牌，请重新授权"
                )

            refreshed = await refresh_access_token(
                creds.refresh_token,
                proxy=proxy,
            )
            creds.access_token = refreshed["access_token"]
            if refreshed.get("refresh_token"):
                creds.refresh_token = refreshed["refresh_token"]
            if refreshed.get("expires_at"):
                creds.expires_at = refreshed["expires_at"]
            if refreshed.get("email"):
                creds.email = refreshed["email"]
            if refreshed.get("account_id"):
                creds.account_id = refreshed["account_id"]
            creds.updated_at = datetime.now(timezone.utc).isoformat()
            self._save()
            logger.info(
                f"{LOG} Codex OAuth 令牌刷新成功 (profile={key}, account={mask_account_id(creds.account_id)})"
            )
            return creds

    async def refresh_profile(
        self,
        profile: str | None = None,
        *,
        proxy: str | None = None,
    ) -> dict[str, Any]:
        """Force-refresh credentials for `profile` and return updated safe status."""
        key = normalize_auth_profile(profile)
        await self.get_valid_credentials(key, proxy=proxy, force_refresh=True)
        return self.get_status(key)

    def disconnect(self, profile: str | None = None) -> dict[str, Any]:
        """Remove stored OAuth credentials and pending flows for `profile`."""
        key = normalize_auth_profile(profile)
        self._profiles.pop(key, None)
        for state in [
            st
            for st, info in self._pending_flows.items()
            if info.get("profile") == key
        ]:
            self._pending_flows.pop(state, None)
        self._save()
        logger.info(f"{LOG} 已解除 Codex OAuth 授权 (profile={key})")
        return self.get_status(key)

    async def fetch_models(
        self,
        profile: str | None = None,
        *,
        proxy: str | None = None,
    ) -> dict[str, Any]:
        """Query Codex `/models` using the profile's OAuth credentials.

        Updates cached `discovered_models` and `default_controller_model`, and
        returns selectable GPT Image models plus discovered controller models.
        """
        key = normalize_auth_profile(profile)
        root = CODEX_DEFAULT_BASE_URL.strip().rstrip("/")
        url = f"{root}/models"
        proxy_url = str(proxy or "").strip() or None

        status_code, payload = await self._fetch_catalog_once(
            key, url, proxy_url=proxy_url, force_refresh=False
        )
        if status_code == 401:
            status_code, payload = await self._fetch_catalog_once(
                key, url, proxy_url=proxy_url, force_refresh=True
            )

        if not 200 <= status_code < 300:
            raise ValueError(
                f"拉取 Codex 账号模型目录失败 (HTTP {status_code})"
            )

        discovered = self._parse_catalog_slugs(payload)
        async with self._lock_for(key):
            creds = self._profiles.get(key)
            if creds is not None and discovered:
                creds.discovered_models = discovered
                if (
                    not creds.default_controller_model
                    or creds.default_controller_model not in discovered
                ):
                    creds.default_controller_model = discovered[0]
                creds.updated_at = datetime.now(timezone.utc).isoformat()
                self._save()

        models: list[dict[str, Any]] = [
            {
                "id": model_id,
                "name": model_id,
                "owned_by": "openai-codex-oauth",
                "description": "GPT Image 模型（通过 Codex OAuth image_generation 工具调用）",
                "likely_image": True,
            }
            for model_id in KNOWN_GPT_IMAGE_MODELS
        ]
        seen = {m["id"] for m in models}
        for slug in discovered:
            if slug in seen:
                continue
            seen.add(slug)
            models.append(
                {
                    "id": slug,
                    "name": slug,
                    "owned_by": "openai-codex-oauth",
                    "description": "账号可用的 Codex 主控模型（生图时使用默认图片模型）",
                    "likely_image": False,
                }
            )

        return {
            "models": models,
            "total": len(models),
            "source_url": url,
            "discovered_controller_models": discovered,
            "default_controller_model": discovered[0] if discovered else "",
        }

    async def _fetch_catalog_once(
        self,
        profile: str,
        url: str,
        *,
        proxy_url: str | None,
        force_refresh: bool,
    ) -> tuple[int, Any]:
        creds = await self.get_valid_credentials(
            profile,
            proxy=proxy_url,
            force_refresh=force_refresh,
        )
        headers = build_codex_backend_headers(
            creds.access_token,
            creds.account_id,
            accept="application/json",
        )
        timeout = aiohttp.ClientTimeout(total=OPENAI_OAUTH_TIMEOUT)
        async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as session:
            async with session.get(
                url,
                params={"client_version": CODEX_CLIENT_VERSION},
                headers=headers,
                proxy=proxy_url,
            ) as resp:
                if not 200 <= resp.status < 300:
                    return resp.status, {}
                raw = bytearray()
                async for chunk in resp.content.iter_chunked(65536):
                    if len(raw) + len(chunk) > MAX_CATALOG_BYTES:
                        raise ValueError("Codex 模型目录响应超出大小限制")
                    raw.extend(chunk)
                try:
                    return resp.status, json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ValueError(
                        f"解析 Codex 模型目录失败: {safe_log_text(exc, 120)}"
                    ) from None

    @staticmethod
    def _parse_catalog_slugs(payload: Any) -> list[str]:
        if not isinstance(payload, dict) or not isinstance(payload.get("models"), list):
            return []
        slugs: list[str] = []
        seen: set[str] = set()
        for item in payload["models"]:
            if not isinstance(item, dict):
                continue
            if item.get("visibility") not in (None, "list"):
                continue
            slug = str(item.get("slug") or "").strip()
            if slug and _MODEL_SLUG_RE.fullmatch(slug) and slug not in seen:
                seen.add(slug)
                slugs.append(slug)
        return slugs
