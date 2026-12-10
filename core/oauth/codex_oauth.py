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
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import mkstemp
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse
from uuid import NAMESPACE_URL, uuid4, uuid5

import aiohttp
from astrbot.api import logger

from ..shared.logging import log_prefix, safe_log_error_body

LOG = log_prefix("CodexOAuth")

OPENAI_OAUTH_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
OPENAI_OAUTH_AUTHORIZE_URL = "https://auth.openai.com/oauth/authorize"
OPENAI_OAUTH_TOKEN_URL = "https://auth.openai.com/oauth/token"
OPENAI_OAUTH_REDIRECT_URI = "http://localhost:1455/auth/callback"
OPENAI_OAUTH_SCOPE = "openid profile email offline_access"
OPENAI_OAUTH_ACCOUNT_CLAIM_PATH = "https://api.openai.com/auth"
OPENAI_OAUTH_TIMEOUT = 25.0

CHATGPT_BACKEND_URL = "https://chatgpt.com/backend-api"
CODEX_DEFAULT_BASE_URL = f"{CHATGPT_BACKEND_URL}/codex"
CODEX_CLIENT_VERSION = "0.171.0"
PROVIDER_ID_FIELD = "__oauth_id"
PENDING_FLOW_TTL_SECONDS = 900.0
TOKEN_REFRESH_SKEW_SECONDS = 120.0
MAX_ACCOUNT_RESPONSE_BYTES = 4 * 1024 * 1024

KNOWN_GPT_IMAGE_MODELS: tuple[str, ...] = (
    "gpt-image-2.6-sunburst",
    "gpt-image-2.6-flare",
    "gpt-image-2.5-sunburst",
    "gpt-image-2.5-flare",
    "gpt-image-2",
)
_MODEL_SLUG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$")
_PROVIDER_ID_RE = re.compile(r"[0-9a-f]{32}")
_LEGACY_PROFILE_RE = re.compile(r"[^0-9A-Za-z_\-]+")


def _legacy_provider_id(profile: Any) -> str:
    name = _LEGACY_PROFILE_RE.sub("_", str(profile or "").strip()).strip("_")
    return uuid5(NAMESPACE_URL, f"astrbot-codex-oauth/{name[:64] or 'default'}").hex


def validate_provider_id(value: Any) -> str:
    if not isinstance(value, str) or not _PROVIDER_ID_RE.fullmatch(value):
        raise ValueError("Codex OAuth 供应商标识无效，请重新打开供应商编辑器")
    return value


class OAuthCredentialsChanged(ValueError):
    """The provider's binding changed during the request."""


class OAuthTokenRejected(ValueError):
    """The authorization server definitively rejected the credentials."""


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
        with suppress(OverflowError, OSError, ValueError):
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
    expires_at = _normalize_expires_at(
        tokens.get("expires_at")
        or data.get("expires_at")
        or data.get("oauth_expires_at")
    ) or extract_exp_from_jwt(access_token)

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
                error_type = (
                    OAuthTokenRejected if resp.status in (400, 401, 403) else ValueError
                )
                raise error_type(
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
        "email": extract_email_from_jwt(access_token)
        or extract_email_from_jwt(id_token),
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
    """One provider's binding and local copy of an OAuth grant."""

    provider_id: str
    grant_id: str
    access_token: str = field(default="", repr=False)
    refresh_token: str = field(default="", repr=False)
    expires_at: str = ""
    email: str = ""
    account_id: str = ""
    discovered_models: list[str] = field(default_factory=list)
    updated_at: str = ""
    token_updated_at: str = ""

    def is_expired(self, *, skew_seconds: float = TOKEN_REFRESH_SKEW_SECONDS) -> bool:
        if not self.access_token:
            return True
        expires_at = _parse_iso_datetime(self.expires_at)
        return expires_at is not None and (
            datetime.now(timezone.utc) + timedelta(seconds=skew_seconds) >= expires_at
        )

    @property
    def default_controller_model(self) -> str:
        return next(iter(self.discovered_models), "")

    def status(self) -> dict[str, Any]:
        authorized = bool(self.access_token or self.refresh_token)
        return {
            "provider_id": self.provider_id,
            "authorized": authorized,
            "email": self.email,
            "account_id_masked": mask_account_id(self.account_id),
            "expires_at": self.expires_at,
            "expired": authorized and self.is_expired(skew_seconds=0),
            "has_refresh_token": bool(self.refresh_token),
            "default_controller_model": self.default_controller_model,
            "discovered_models": list(self.discovered_models),
            "updated_at": self.updated_at,
        }

    def use_tokens(self, source: CodexOAuthCredentials) -> None:
        self.access_token = source.access_token
        self.refresh_token = source.refresh_token
        self.expires_at = source.expires_at
        self.email = source.email
        self.token_updated_at = source.token_updated_at
        self.updated_at = max(self.updated_at, source.token_updated_at)


def _read_credentials(provider_id: str, raw: dict[str, Any]) -> CodexOAuthCredentials:
    def get(key: str) -> str:
        return str(raw.get(key) or "").strip()

    models = raw.get("discovered_models")
    discovered = (
        [m for m in models if isinstance(m, str) and m]
        if isinstance(models, list)
        else []
    )
    grant_id = get("grant_id")
    old_default = get("default_controller_model")
    if old_default:
        discovered = [old_default, *(m for m in discovered if m != old_default)]
    return CodexOAuthCredentials(
        provider_id=provider_id,
        grant_id=grant_id if _PROVIDER_ID_RE.fullmatch(grant_id) else provider_id,
        access_token=get("access_token"),
        refresh_token=get("refresh_token"),
        expires_at=get("expires_at"),
        email=get("email"),
        account_id=get("account_id"),
        discovered_models=discovered,
        updated_at=get("updated_at"),
        token_updated_at=get("token_updated_at") or get("updated_at"),
    )


class CodexOAuthStore:
    """Store bindings by provider, with separate files for credentials copied by the user."""

    def __init__(self, data_dir: Path):
        self.directory = data_dir / "codex_oauth"
        self._legacy_file = data_dir / "codex_oauth_credentials.json"
        self._bindings: dict[str, CodexOAuthCredentials] = {}
        self._files: dict[str, Path] = {}
        self._saved_providers: set[str] = set()
        self._refresh_locks: dict[str, asyncio.Lock] = {}
        self._pending_flows: dict[str, dict[str, Any]] = {}
        self._completing: dict[str, object] = {}
        self._load()
        self._migrate_legacy_file()

    def _load(self) -> None:
        for path in sorted(self.directory.glob("*/*.json")):
            provider_id = path.parent.name
            if not _PROVIDER_ID_RE.fullmatch(provider_id):
                continue
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(raw, dict):
                    continue
                creds = _read_credentials(provider_id, raw)
            except (OSError, ValueError):
                logger.warning(f"{LOG} 读取供应商 OAuth 凭据失败 (id={provider_id})")
                continue
            previous = self._bindings.get(provider_id)
            if previous is None or creds.updated_at > previous.updated_at:
                self._bindings[provider_id] = creds
                self._files[provider_id] = path

        # A refresh may have persisted only some copies before an interruption.
        latest: dict[str, CodexOAuthCredentials] = {}
        for creds in self._bindings.values():
            previous = latest.get(creds.grant_id)
            if previous is None or creds.token_updated_at > previous.token_updated_at:
                latest[creds.grant_id] = creds
        for creds in self._bindings.values():
            source = latest[creds.grant_id]
            if source.token_updated_at > creds.token_updated_at:
                creds.use_tokens(source)
                try:
                    self._persist(creds)
                except OSError:
                    logger.warning(
                        f"{LOG} 写入恢复后的 OAuth 令牌失败 (id={creds.provider_id})"
                    )

    def _migrate_legacy_file(self) -> None:
        if not self._legacy_file.is_file():
            return
        try:
            raw = json.loads(self._legacy_file.read_text(encoding="utf-8"))
            profiles = raw.get("profiles") if isinstance(raw, dict) else None
            if not isinstance(profiles, dict):
                raise TypeError("旧凭据文件格式无效")
            for profile, data in profiles.items():
                if not isinstance(data, dict):
                    raise TypeError("旧凭据记录格式无效")
                provider_id = _legacy_provider_id(profile)
                if provider_id not in self._bindings:
                    creds = _read_credentials(provider_id, data)
                    if source := self._find_grant(
                        creds.refresh_token, creds.account_id
                    ):
                        creds.grant_id = source.grant_id
                    self._persist(creds)
                    self._bindings[provider_id] = creds
            self._legacy_file.unlink()
        except (OSError, TypeError, ValueError):
            logger.warning(f"{LOG} 旧版 OAuth 凭据未完全迁移，已保留旧文件")
        else:
            logger.info(f"{LOG} 已迁移旧版 OAuth 凭据至 codex_oauth 目录")

    def _persist(self, creds: CodexOAuthCredentials) -> None:
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        directory = self.directory / creds.provider_id
        directory.mkdir(mode=0o700, exist_ok=True)
        label = quote(creds.email, safe="@._+-").strip(".") if creds.email else ""
        if len(label) > 180:
            label = f"{label[:150]}-{hashlib.sha256(label.encode()).hexdigest()[:16]}"
        is_device_name = re.fullmatch(
            r"CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9]", label.split(".")[0], re.IGNORECASE
        )
        if is_device_name:
            label = "_" + label
        path = directory / f"{label or 'unknown-email'}.json"
        fd, temp_name = mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                json.dump(asdict(creds), stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            os.replace(temp_name, path)
        finally:
            Path(temp_name).unlink(missing_ok=True)
        self._files[creds.provider_id] = path
        # Persist the new binding before removing a previous email filename.
        for previous in directory.glob("*.json"):
            if previous != path and previous.resolve() != path.resolve():
                with suppress(OSError):
                    previous.unlink()

    def prepare_providers(self, providers: Any, *, legacy_config: bool = False) -> bool:
        """Assign stable IDs and persist bindings for providers saved in settings."""
        if not isinstance(providers, list):
            return False
        items = [
            item
            for item in providers
            if isinstance(item, dict) and item.get("__template_key") == "codex_oauth"
        ]
        occupied = {
            item[PROVIDER_ID_FIELD]
            for item in items
            if isinstance(item.get(PROVIDER_ID_FIELD), str)
            and _PROVIDER_ID_RE.fullmatch(item[PROVIDER_ID_FIELD])
        }
        saved: set[str] = set()
        changed = False
        for item in items:
            provider_id = item.get(PROVIDER_ID_FIELD)
            has_legacy_profile = "auth_profile" in item
            old_profile = item.pop("auth_profile", None)
            changed |= has_legacy_profile
            if not isinstance(provider_id, str) or provider_id not in occupied:
                legacy_id = (
                    _legacy_provider_id(old_profile)
                    if has_legacy_profile or legacy_config
                    else ""
                )
                if (
                    legacy_id in self._bindings
                    and legacy_id not in occupied
                    and legacy_id not in saved
                ):
                    provider_id = legacy_id
                else:
                    provider_id = uuid4().hex
                    if source := self._bindings.get(legacy_id):
                        self._bind(self._copy(source, provider_id))
                item[PROVIDER_ID_FIELD] = provider_id
                changed = True
            elif provider_id in saved:
                source_id, provider_id = provider_id, uuid4().hex
                if source := self._bindings.get(source_id):
                    self._bind(self._copy(source, provider_id))
                item[PROVIDER_ID_FIELD] = provider_id
                changed = True
            if provider_id not in self._files and (
                creds := self._bindings.get(provider_id)
            ):
                self._persist(creds)
            saved.add(provider_id)
        self._saved_providers = saved
        return changed

    def get_status(self, provider_id: str) -> dict[str, Any]:
        validate_provider_id(provider_id)
        creds = self._bindings.get(provider_id)
        return (creds or CodexOAuthCredentials(provider_id, "")).status()

    def list_credentials(self, target_id: str) -> list[dict[str, Any]]:
        return [
            {
                "provider_id": creds.provider_id,
                "email": creds.email,
                "account_id_masked": mask_account_id(creds.account_id),
            }
            for creds in sorted(
                self._bindings.values(), key=lambda item: item.email.casefold()
            )
            if creds.provider_id != target_id
            and creds.provider_id in self._files
            and creds.account_id
            and (creds.access_token or creds.refresh_token)
            and (creds.refresh_token or not creds.is_expired(skew_seconds=0))
        ]

    def _bind(self, creds: CodexOAuthCredentials) -> None:
        if (
            creds.provider_id in self._saved_providers
            or creds.provider_id in self._files
        ):
            self._persist(creds)
        self._bindings[creds.provider_id] = creds

    @staticmethod
    def _copy(source: CodexOAuthCredentials, provider_id: str) -> CodexOAuthCredentials:
        return replace(
            source,
            provider_id=provider_id,
            discovered_models=list(source.discovered_models),
            updated_at=datetime.now(timezone.utc).isoformat(),
        )

    def copy_credentials(
        self,
        source_id: str,
        target_id: str,
        *,
        required: bool = True,
    ) -> dict[str, Any]:
        source = self._bindings.get(validate_provider_id(source_id))
        validate_provider_id(target_id)
        if source_id == target_id:
            raise ValueError("请选择另一份登录凭据")
        if not source or not (source.access_token or source.refresh_token):
            if required:
                raise ValueError("所选登录凭据已失效或已被解除")
        else:
            self._cancel_flow(target_id)
            self._bind(self._copy(source, target_id))
        return self.get_status(target_id)

    def _find_grant(
        self,
        refresh_token: str,
        account_id: str,
    ) -> CodexOAuthCredentials | None:
        if not refresh_token:
            return None
        return next(
            (
                binding
                for binding in self._bindings.values()
                if binding.refresh_token == refresh_token
                and binding.account_id
                and (not account_id or binding.account_id == account_id)
            ),
            None,
        )

    def _cancel_flow(self, provider_id: str) -> None:
        self._pending_flows.pop(provider_id, None)
        self._completing.pop(provider_id, None)

    def start_flow(self, provider_id: str) -> dict[str, str]:
        validate_provider_id(provider_id)
        self._cancel_flow(provider_id)
        now = time.monotonic()
        self._pending_flows = {
            key: value
            for key, value in self._pending_flows.items()
            if value["expires_at"] > now
        }
        flow = create_pkce_flow()
        self._pending_flows[provider_id] = {
            "verifier": flow["verifier"],
            "state": flow["state"],
            "expires_at": now + PENDING_FLOW_TTL_SECONDS,
        }
        return {"authorize_url": flow["authorize_url"]}

    async def complete_flow(
        self,
        raw_input: str,
        *,
        provider_id: str,
        proxy: str | None = None,
    ) -> dict[str, Any]:
        validate_provider_id(provider_id)
        raw_input = raw_input.strip()
        if not raw_input:
            raise ValueError("请粘贴授权回调地址或 auth.json 内容")
        importing = raw_input.startswith("{")
        if importing:
            tokens = parse_auth_json(raw_input)
        else:
            code, state = parse_authorization_input(raw_input)
            flow = self._pending_flows.get(provider_id)
            if not flow or flow["expires_at"] <= time.monotonic():
                if provider_id in self._completing:
                    raise ValueError("正在完成授权，请稍后刷新授权状态")
                raise ValueError("授权链接已过期或不存在，请重新获取授权链接")
            if state and not secrets.compare_digest(
                state.encode(), flow["state"].encode()
            ):
                raise ValueError("授权回调与当前供应商的登录链接不匹配")

        self._pending_flows.pop(provider_id, None)
        operation = object()
        self._completing[provider_id] = operation
        try:
            if not importing:
                tokens = await exchange_authorization_code(
                    code, flow["verifier"], proxy=proxy
                )
            elif not tokens["access_token"]:
                refreshed = await refresh_access_token(
                    tokens["refresh_token"], proxy=proxy
                )
                tokens.update({key: value for key, value in refreshed.items() if value})

            if self._completing.get(provider_id) is not operation:
                raise OAuthCredentialsChanged("授权已变更，请重新打开供应商编辑器")
            if not tokens["account_id"]:
                raise ValueError("凭据缺少 chatgpt_account_id，请重新授权")
            old = self._bindings.get(provider_id)
            same_account = old is not None and old.account_id == tokens["account_id"]
            if same_account:
                tokens["email"] = tokens["email"] or old.email
                tokens["refresh_token"] = tokens["refresh_token"] or old.refresh_token
            source = self._find_grant(tokens["refresh_token"], tokens["account_id"])
            now = datetime.now(timezone.utc).isoformat()
            creds = CodexOAuthCredentials(
                provider_id,
                source.grant_id if source else uuid4().hex,
                **tokens,
                discovered_models=list(old.discovered_models) if same_account else [],
                updated_at=now,
                token_updated_at=now,
            )
            self._bind(creds)
            return creds.status()
        finally:
            if self._completing.get(provider_id) is operation:
                self._completing.pop(provider_id, None)

    def require_binding(
        self,
        provider_id: str,
        expected: CodexOAuthCredentials | None = None,
    ) -> CodexOAuthCredentials:
        creds = self._bindings.get(validate_provider_id(provider_id))
        if expected is not None and creds is not expected:
            raise OAuthCredentialsChanged("供应商 OAuth 授权已变更，请重新发起请求")
        if not creds or not (creds.access_token or creds.refresh_token):
            raise OAuthTokenRejected("当前 Codex OAuth 供应商尚未授权")
        if not creds.account_id:
            raise OAuthTokenRejected(
                "当前 Codex OAuth 凭据缺少 chatgpt_account_id，请重新授权"
            )
        return creds

    async def get_valid_credentials(
        self,
        provider_id: str,
        *,
        proxy: str | None = None,
        force_refresh: bool = False,
        expected: CodexOAuthCredentials | None = None,
        rejected_token: str | None = None,
    ) -> CodexOAuthCredentials:
        creds = self.require_binding(provider_id, expected)
        skew = TOKEN_REFRESH_SKEW_SECONDS if creds.refresh_token else 0
        if not force_refresh and not creds.is_expired(skew_seconds=skew):
            return creds
        if force_refresh and rejected_token is None:
            rejected_token = creds.access_token
        lock = self._refresh_locks.setdefault(creds.grant_id, asyncio.Lock())
        async with lock:
            self.require_binding(provider_id, creds)
            if not creds.is_expired(skew_seconds=skew) and (
                not force_refresh or creds.access_token != rejected_token
            ):
                return creds
            if not creds.refresh_token:
                raise OAuthTokenRejected("当前 Codex OAuth 无刷新令牌，请重新授权")
            tokens = await refresh_access_token(creds.refresh_token, proxy=proxy)
            if tokens.get("account_id") not in (None, "", creds.account_id):
                raise OAuthTokenRejected("OAuth 令牌对应的账号已变化，请重新授权")
            now = datetime.now(timezone.utc).isoformat()
            latest = replace(
                creds,
                access_token=tokens["access_token"],
                refresh_token=tokens.get("refresh_token") or creds.refresh_token,
                expires_at=tokens.get("expires_at") or "",
                email=tokens.get("email") or creds.email,
                token_updated_at=now,
            )
            copies = [
                binding
                for binding in self._bindings.values()
                if binding.grant_id == creds.grant_id
            ]
            for binding in copies:
                binding.use_tokens(latest)
            failed: OSError | None = None
            for binding in copies:
                if binding.provider_id in self._files:
                    try:
                        self._persist(binding)
                    except OSError as exc:
                        logger.warning(
                            f"{LOG} 保存 OAuth 令牌失败 (id={binding.provider_id})"
                        )
                        if binding is creds:
                            failed = exc
            if failed is not None:
                raise failed
            return self.require_binding(provider_id, creds)

    def disconnect(self, provider_id: str) -> dict[str, Any]:
        validate_provider_id(provider_id)
        self._cancel_flow(provider_id)
        if provider_id in self._files:
            directory = self.directory / provider_id
            for path in directory.glob("*.json"):
                path.unlink()
            self._files.pop(provider_id, None)
            with suppress(OSError):
                directory.rmdir()
        self._bindings.pop(provider_id, None)
        return self.get_status(provider_id)

    async def fetch_models(
        self,
        provider_id: str,
        *,
        proxy: str | None = None,
        expected: CodexOAuthCredentials | None = None,
    ) -> dict[str, Any]:
        url = f"{CODEX_DEFAULT_BASE_URL}/models"
        creds, payload = await self._fetch_account_json(
            provider_id,
            url,
            operation="拉取 Codex 账号模型目录",
            proxy=proxy,
            expected=expected,
            params={"client_version": CODEX_CLIENT_VERSION},
        )
        discovered = self._parse_catalog_slugs(payload)
        if discovered != creds.discovered_models:
            creds.discovered_models = discovered
            creds.updated_at = datetime.now(timezone.utc).isoformat()
            self._bind(creds)
        models = [
            {
                "id": model_id,
                "name": model_id,
                "owned_by": "openai-codex-oauth",
                "description": "GPT Image 模型",
                "likely_image": True,
            }
            for model_id in KNOWN_GPT_IMAGE_MODELS
        ]
        models.extend(
            {
                "id": slug,
                "name": slug,
                "owned_by": "openai-codex-oauth",
                "description": "Codex 主控聊天模型",
                "likely_image": False,
            }
            for slug in discovered
            if slug not in KNOWN_GPT_IMAGE_MODELS
        )
        return {
            "models": models,
            "total": len(models),
            "source_url": url,
            "discovered_models": list(discovered),
            "default_controller_model": creds.default_controller_model,
        }

    async def fetch_usage(
        self,
        provider_id: str,
        *,
        proxy: str | None = None,
    ) -> list[dict[str, Any]]:
        """Read the included Codex usage windows for the bound account."""
        _, payload = await self._fetch_account_json(
            provider_id,
            f"{CHATGPT_BACKEND_URL}/wham/usage",
            operation="查询 Codex 额度",
            proxy=proxy,
        )
        limits = payload.get("rate_limit")
        if not isinstance(limits, dict):
            return []
        windows = []
        for key in ("primary_window", "secondary_window"):
            window = limits.get(key)
            if not isinstance(window, dict):
                continue
            used_percent = window.get("used_percent")
            if (
                isinstance(used_percent, bool)
                or not isinstance(used_percent, int | float)
                or not 0 <= used_percent < float("inf")
            ):
                continue
            duration = window.get("limit_window_seconds")
            reset_at = window.get("reset_at")
            windows.append(
                {
                    "key": key,
                    "remaining_percent": round(max(0, 100 - used_percent), 1),
                    "limit_window_seconds": duration
                    if type(duration) is int and duration > 0
                    else None,
                    "reset_at": reset_at
                    if type(reset_at) is int and 0 < reset_at <= 8_640_000_000_000
                    else None,
                }
            )
        return windows

    async def _fetch_account_json(
        self,
        provider_id: str,
        url: str,
        *,
        operation: str,
        proxy: str | None,
        expected: CodexOAuthCredentials | None = None,
        params: dict[str, str] | None = None,
    ) -> tuple[CodexOAuthCredentials, dict[str, Any]]:
        creds = await self.get_valid_credentials(
            provider_id, proxy=proxy, expected=expected
        )
        rejected_token = creds.access_token
        status_code, payload = await self._get_account_json(
            creds, url, proxy=proxy, params=params
        )
        if status_code == 401:
            creds = await self.get_valid_credentials(
                provider_id,
                proxy=proxy,
                force_refresh=True,
                expected=creds,
                rejected_token=rejected_token,
            )
            status_code, payload = await self._get_account_json(
                creds, url, proxy=proxy, params=params
            )
        self.require_binding(provider_id, creds)
        if not 200 <= status_code < 300:
            raise ValueError(f"{operation}失败 (HTTP {status_code})")
        if not isinstance(payload, dict):
            raise ValueError(f"{operation}失败，服务端返回格式异常")
        return creds, payload

    async def _get_account_json(
        self,
        creds: CodexOAuthCredentials,
        url: str,
        *,
        proxy: str | None,
        params: dict[str, str] | None,
    ) -> tuple[int, Any]:
        headers = build_codex_backend_headers(
            creds.access_token,
            creds.account_id,
            accept="application/json",
        )
        timeout = aiohttp.ClientTimeout(total=OPENAI_OAUTH_TIMEOUT)
        async with (
            aiohttp.ClientSession(timeout=timeout, trust_env=True) as session,
            session.get(
                url,
                params=params,
                headers=headers,
                proxy=proxy,
            ) as resp,
        ):
            if not 200 <= resp.status < 300:
                return resp.status, None
            raw = bytearray()
            async for chunk in resp.content.iter_chunked(65536):
                if len(raw) + len(chunk) > MAX_ACCOUNT_RESPONSE_BYTES:
                    raise ValueError("Codex 账号接口响应超出大小限制")
                raw.extend(chunk)
            try:
                return resp.status, json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ValueError("解析 Codex 账号接口响应失败") from None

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
