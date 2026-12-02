"""AI 猜文件名的 API 客户端：OpenAI 兼容 Chat Completions。

双预设（DeepSeek 官方 / Stone 中转站，默认 Stone）；endpoint 与 model 从本机设置读，
endpoint 不写进代码与仓库。一次调用只送一个文件名，temperature 固定 0.1，超时默认
30 秒。key 只用于 Authorization 头，绝不进入日志、错误原文或留痕；错误按类别抛出，
消息里只有类别与 HTTP 状态码。

请求走项目共享的 `HttpTransport`，测试可以注入替身，不触网。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from . import interface_text
from .ai_filename_guess import DEFAULT_MODEL
from .ai_filename_guess_prompt import guess_messages
from .http import HttpRequest, HttpxTransport, HttpTransport, response_text
from .project_root import PROJECT_ROOT
from .user_agent import USER_AGENT

#: 服务商预设 id；显示名在 `server:labels.aiFilenameGuess.preset.<id>`（ADR-0159）。
PRESETS = ("deepseek", "stone")
DEFAULT_PRESET = "stone"
TEMPERATURE = 0.1
DEFAULT_TIMEOUT = 30.0
#: 一次返回最多读多少字节；模型输出远小于这个数，超出按不合格处理。
MAX_RESPONSE_BYTES = 1024 * 1024

#: 站内提示词是数据，不进源码（ADR-0159 第四条）；见 `resources/ai_filename_guess/error-hints.json`。
_HINTS = json.loads(
    (PROJECT_ROOT / "resources" / "ai_filename_guess" / "error-hints.json").read_text(encoding="utf-8"))
#: 余额不足的站内提示词；402 之外再认这几种写法。
_BALANCE_HINTS = tuple(_HINTS["balance"])
_RATE_HINTS = tuple(_HINTS["rate"])
_KEY_HINTS = tuple(_HINTS["key"])

_PRESET_LABEL_CODES = {provider: f"labels.aiFilenameGuess.preset.{provider}" for provider in PRESETS}


def preset_label(provider: str, language: str = interface_text.SOURCE_LANGUAGE) -> str:
    """服务商预设的显示名；没登记的 provider 原样返回。"""
    code = _PRESET_LABEL_CODES.get(provider)
    return interface_text.text(f"server:{code}", None, language) if code else provider


class GuessApiError(RuntimeError):
    """API 调用失败；`kind` 是稳定分类，消息里不含 key。"""

    kind = "api_error"

    def __init__(self, message: str, *, status: int | None = None) -> None:
        self.status = status
        super().__init__(message)


class MissingApiKey(GuessApiError):
    kind = "missing_key"

    def __init__(self) -> None:
        super().__init__("AI filename guess API key is not configured")


class InvalidApiKey(GuessApiError):
    kind = "invalid_key"


class RateLimited(GuessApiError):
    kind = "rate_limited"


class GuessTimeout(GuessApiError):
    kind = "timeout"


class InsufficientBalance(GuessApiError):
    kind = "insufficient_balance"


class ApiUnavailable(GuessApiError):
    kind = "unavailable"


class InvalidApiResponse(GuessApiError):
    kind = "invalid_api_response"


@dataclass(frozen=True)
class GuessClientConfig:
    """一次调用需要的服务商坐标；`endpoint` 只来自本机设置。"""

    provider: str = DEFAULT_PRESET
    endpoint: str = ""
    model: str = DEFAULT_MODEL
    timeout: float = DEFAULT_TIMEOUT

    @classmethod
    def from_settings(cls, settings: object) -> "GuessClientConfig":
        """从 `settings_file.PeachConfig` 或同形的对象读 `ai_filename_guess`。"""
        raw = getattr(settings, "ai_filename_guess", settings)
        provider = str(getattr(raw, "provider", "") or DEFAULT_PRESET).strip().lower()
        endpoint = str(getattr(raw, "endpoint", "") or "").strip()
        model = str(getattr(raw, "model", "") or DEFAULT_MODEL).strip()
        timeout = float(getattr(raw, "timeout", DEFAULT_TIMEOUT) or DEFAULT_TIMEOUT)
        return cls(provider=provider, endpoint=endpoint, model=model, timeout=timeout)

    @property
    def configured(self) -> bool:
        """有没有可用的 endpoint；没有就不调用，也不留痕。"""
        return bool(self.endpoint) and self.provider in PRESETS

    def validate(self) -> None:
        if self.provider not in PRESETS:
            raise ValueError(f"unknown AI filename guess preset: {self.provider}")
        if not self.model:
            raise ValueError("AI filename guess model must not be empty")
        if self.timeout <= 0:
            raise ValueError("AI filename guess timeout must be positive")
        if not self.configured:
            return
        parsed = urlsplit(self.endpoint)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("AI filename guess endpoint must be an http(s) URL")


def chat_completions_url(endpoint: str) -> str:
    """OpenAI 兼容入口；endpoint 是 base URL，已带完整路径时原样使用。"""
    base = str(endpoint or "").strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


class FilenameGuessClient:
    """一次一个文件名；调用方负责解析、校验与格式重试。"""

    def __init__(self, config: GuessClientConfig, api_key: str | None, *,
                 transport: HttpTransport | None = None) -> None:
        config.validate()
        self.config = config
        self._api_key = api_key
        self._transport = transport or HttpxTransport()

    def complete(self, filename: object, *, format_retry: bool = False) -> str:
        """发一次请求，返回 assistant 的文本内容。"""
        if not self._api_key:
            raise MissingApiKey()
        request = HttpRequest(
            "POST",
            chat_completions_url(self.config.endpoint),
            {
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
            json.dumps(
                {
                    "model": self.config.model,
                    "messages": guess_messages(filename, format_retry=format_retry),
                    "temperature": TEMPERATURE,
                    "stream": False,
                },
                ensure_ascii=False,
            ).encode("utf-8"),
        )
        try:
            response = self._transport(request, self.config.timeout, MAX_RESPONSE_BYTES)
        except (httpx.TimeoutException, TimeoutError) as error:
            raise GuessTimeout("AI filename guess request timed out") from error
        except (httpx.HTTPError, OSError) as error:
            raise ApiUnavailable("AI filename guess request failed") from error
        return _content(response)


def _content(response) -> str:
    """校验状态码并取出 assistant 文本；错误分类不读 key。"""
    body = response_text(response)
    if response.status != 200:
        raise _status_error(response.status, body)
    try:
        payload = json.loads(body)
    except (ValueError, TypeError) as error:
        raise InvalidApiResponse("AI filename guess returned invalid JSON") from error
    choices = payload.get("choices") if isinstance(payload, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise InvalidApiResponse("AI filename guess returned no choices")
    message = choices[0].get("message")
    content = message.get("content") if isinstance(message, dict) else None
    if not isinstance(content, str):
        raise InvalidApiResponse("AI filename guess returned no message content")
    return content


def _status_error(status: int, body: str) -> GuessApiError:
    lowered = (body or "").casefold()
    if status in (401, 403) or any(hint in lowered for hint in _KEY_HINTS):
        return InvalidApiKey(f"AI filename guess rejected the API key (HTTP {status})", status=status)
    if status == 402 or any(hint in lowered for hint in _BALANCE_HINTS):
        return InsufficientBalance(
            f"AI filename guess account has insufficient balance (HTTP {status})", status=status)
    if status == 429 or any(hint in lowered for hint in _RATE_HINTS):
        return RateLimited(f"AI filename guess was rate limited (HTTP {status})", status=status)
    if status >= 500:
        return ApiUnavailable(
            f"AI filename guess service is unavailable (HTTP {status})", status=status)
    return GuessApiError(f"AI filename guess returned HTTP {status}", status=status)
