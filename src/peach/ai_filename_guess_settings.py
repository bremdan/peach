"""AI filename guess local settings: snapshot, save, connection test and threshold audit.

The settings live in the ``[ai_filename_guess]`` section of ``config.toml`` via
``settings_file``. The API key only goes to the OS credential store through the
``ai_filename_guess_credentials`` module; this module never reads it back into a
response, log line, error message or export.

The feature switch is off by default. Turning it on requires an endpoint, a stored
key and a successful connection test whose verified provider coordinates still match
the configuration being saved. Threshold changes are appended to a small JSONL audit
file under the state directory, so every adjustment leaves a trace.
"""
from __future__ import annotations

import hashlib
import json
import logging
import time
from dataclasses import replace
from pathlib import Path

from filelock import FileLock, Timeout

from . import settings_file
from .ai_filename_guess import DEFAULT_MODEL
from .ai_filename_guess_client import (
    DEFAULT_PRESET,
    PRESETS,
    FilenameGuessClient,
    GuessApiError,
    GuessClientConfig,
)
from .ai_filename_guess_credentials import ApiKeyStore, CredentialStoreUnavailable
from .ai_filename_guess_response import InvalidGuessResponse, parse_guess
from .user_messages import UserValueError

LOGGER = logging.getLogger(__name__)

#: Both thresholds follow the finished spec. The high tier may be raised but never
#: lowered below 0.8; the review tier stays at or below the high tier.
DEFAULT_AUTO_THRESHOLD = 0.8
MIN_AUTO_THRESHOLD = 0.8
DEFAULT_REVIEW_THRESHOLD = 0.4
DEFAULT_BATCH_INTERVAL = 2
MIN_BATCH_INTERVAL = 1
MAX_BATCH_INTERVAL = 3600
DEFAULT_BATCH_LIMIT = 200
MAX_BATCH_LIMIT = 200

#: One harmless filename is sent for the connection test; no library data leaves.
TEST_FILENAME = "sample-000.mp4"
HISTORY_FILENAME = "threshold-history.jsonl"
HISTORY_LIMIT = 20


def _error(code: str, **params: object) -> UserValueError:
    return UserValueError(code, params)


def _default_store() -> ApiKeyStore | None:
    """Build the OS credential store lazily; ``None`` means it is unavailable here."""
    try:
        return ApiKeyStore()
    except CredentialStoreUnavailable:
        return None


def _effective(raw) -> tuple[str, str, str]:
    provider = str(getattr(raw, "provider", "") or DEFAULT_PRESET).strip().lower()
    endpoint = str(getattr(raw, "endpoint", "") or "").strip()
    model = str(getattr(raw, "model", "") or DEFAULT_MODEL).strip()
    return provider, endpoint, model


def _signature(provider: str, endpoint: str, model: str) -> str:
    payload = "\0".join((provider, endpoint, model))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _history_path(config: settings_file.PeachConfig) -> Path:
    return config.directory("state") / "ai-filename-guess" / HISTORY_FILENAME


def _read_history(config: settings_file.PeachConfig) -> list[dict[str, object]]:
    path = _history_path(config)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError):
        return []
    entries: list[dict[str, object]] = []
    for line in lines[-HISTORY_LIMIT:]:
        try:
            item = json.loads(line)
        except (TypeError, ValueError):
            continue
        if isinstance(item, dict):
            entries.append(item)
    return entries


def _append_history(config: settings_file.PeachConfig, auto: float, review: float) -> None:
    path = _history_path(config)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  "auto_threshold": auto, "review_threshold": review}
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=True, sort_keys=True) + "\n")
    except OSError:
        LOGGER.warning("AI filename guess threshold audit could not be written", exc_info=True)


def _key_present(store: ApiKeyStore | None, provider: str) -> tuple[bool, bool]:
    """Return ``(available, present)`` without exposing the key itself."""
    if store is None:
        return False, False
    try:
        return True, bool(store.load(provider=provider))
    except (CredentialStoreUnavailable, ValueError):
        return False, False


def snapshot(config: settings_file.PeachConfig | None = None,
             key_store: ApiKeyStore | None = None) -> dict[str, object]:
    config = config or settings_file.load_config()
    raw = config.ai_filename_guess
    provider, endpoint, model = _effective(raw)
    store = key_store if key_store is not None else _default_store()
    credential_available, key_present = _key_present(store, provider)
    signature = _signature(provider, endpoint, model)
    return {
        "provider": provider,
        "endpoint": endpoint,
        "model": model,
        "timeout": int(raw.timeout),
        "enabled": bool(raw.enabled),
        "auto_threshold": float(raw.auto_threshold),
        "review_threshold": float(raw.review_threshold),
        "batch_interval": int(raw.batch_interval),
        "batch_limit": int(raw.batch_limit),
        "key_present": key_present,
        "credential_available": credential_available,
        "connection_test_passed": bool(endpoint) and raw.verified_signature == signature,
        "presets": list(PRESETS),
        "defaults": {
            "provider": DEFAULT_PRESET,
            "model": DEFAULT_MODEL,
            "auto_threshold": DEFAULT_AUTO_THRESHOLD,
            "review_threshold": DEFAULT_REVIEW_THRESHOLD,
            "batch_interval": DEFAULT_BATCH_INTERVAL,
            "batch_limit": DEFAULT_BATCH_LIMIT,
        },
        "min_auto_threshold": MIN_AUTO_THRESHOLD,
        "min_batch_interval": MIN_BATCH_INTERVAL,
        "max_batch_interval": MAX_BATCH_INTERVAL,
        "max_batch_limit": MAX_BATCH_LIMIT,
        "threshold_history": _read_history(config),
    }


def _text(body: dict, key: str, current: str) -> str:
    value = body.get(key, current)
    if not isinstance(value, str):
        raise _error("api.configuration.aiFilenameGuess.fieldNotText", field=key)
    return value.strip()


def _boolean(body: dict, key: str, current: bool) -> bool:
    value = body.get(key, current)
    if not isinstance(value, bool):
        raise _error("api.configuration.aiFilenameGuess.fieldNotBoolean", field=key)
    return value


def _integer(body: dict, key: str, current: int) -> int:
    value = body.get(key, current)
    if isinstance(value, bool) or not isinstance(value, int):
        raise _error("api.configuration.aiFilenameGuess.fieldNotInteger", field=key)
    return int(value)


def _number(body: dict, key: str, current: float) -> float:
    value = body.get(key, current)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _error("api.configuration.aiFilenameGuess.fieldNotNumber", field=key)
    return float(value)


def _validate(provider: str, endpoint: str, model: str, timeout: int, enabled: bool,
              auto: float, review: float, interval: int, limit: int) -> None:
    if provider not in PRESETS:
        raise _error("api.configuration.aiFilenameGuess.unknownPreset")
    if not model:
        raise _error("api.configuration.aiFilenameGuess.modelRequired")
    if timeout <= 0:
        raise _error("api.configuration.aiFilenameGuess.timeoutInvalid")
    if not MIN_AUTO_THRESHOLD <= auto <= 1.0:
        raise _error("api.configuration.aiFilenameGuess.autoThresholdInvalid",
                     minimum=MIN_AUTO_THRESHOLD)
    if not 0.0 <= review <= auto:
        raise _error("api.configuration.aiFilenameGuess.reviewThresholdInvalid")
    if not MIN_BATCH_INTERVAL <= interval <= MAX_BATCH_INTERVAL:
        raise _error("api.configuration.aiFilenameGuess.batchIntervalInvalid")
    if not 1 <= limit <= MAX_BATCH_LIMIT:
        raise _error("api.configuration.aiFilenameGuess.batchLimitInvalid",
                     maximum=MAX_BATCH_LIMIT)
    if enabled or endpoint:
        try:
            GuessClientConfig(provider=provider, endpoint=endpoint, model=model,
                              timeout=float(timeout)).validate()
        except ValueError:
            raise _error("api.configuration.aiFilenameGuess.endpointInvalid") from None


def save(body: dict, *, config: settings_file.PeachConfig | None = None,
         key_store: ApiKeyStore | None = None) -> dict[str, object]:
    if not isinstance(body, dict):
        raise TypeError("AI filename guess settings body must be an object")
    config = config or settings_file.load_config()
    raw = config.ai_filename_guess
    provider, endpoint, model = _effective(raw)
    provider = _text(body, "provider", provider).lower()
    endpoint = _text(body, "endpoint", endpoint)
    model = _text(body, "model", model)
    timeout = _integer(body, "timeout", int(raw.timeout))
    enabled = _boolean(body, "enabled", bool(raw.enabled))
    auto = _number(body, "auto_threshold", float(raw.auto_threshold))
    review = _number(body, "review_threshold", float(raw.review_threshold))
    interval = _integer(body, "batch_interval", int(raw.batch_interval))
    limit = _integer(body, "batch_limit", int(raw.batch_limit))
    _validate(provider, endpoint, model, timeout, enabled, auto, review, interval, limit)

    store = key_store if key_store is not None else _default_store()
    api_key = body.get("api_key")
    if api_key is not None and not isinstance(api_key, str):
        raise _error("api.configuration.aiFilenameGuess.fieldNotText", field="api_key")
    clear_key = body.get("clear_key") is True
    key_changed = bool(api_key and api_key.strip()) or clear_key
    if key_changed and store is None:
        raise CredentialStoreUnavailable()
    if key_changed and enabled:
        # A new key was never verified against the service; test it first.
        raise _error("api.configuration.aiFilenameGuess.testRequired")

    signature = _signature(provider, endpoint, model)
    verified = str(raw.verified_signature or "")
    if enabled:
        if not endpoint:
            raise _error("api.configuration.aiFilenameGuess.endpointRequired")
        if verified != signature:
            raise _error("api.configuration.aiFilenameGuess.testRequired")
        available, present = _key_present(store, provider)
        if not available:
            raise CredentialStoreUnavailable()
        if not present:
            raise _error("api.configuration.aiFilenameGuess.keyRequired")

    if store is not None:
        if clear_key:
            store.delete(provider=provider)
        elif api_key and api_key.strip():
            store.save(api_key.strip(), provider=provider)

    if key_changed:
        verified = ""
    elif not enabled and verified != signature:
        # Coordinates changed after the last test; the old pass no longer applies.
        verified = ""
    changed = auto != float(raw.auto_threshold) or review != float(raw.review_threshold)
    updated = replace(config, ai_filename_guess=replace(
        raw, provider=provider, endpoint=endpoint, model=model, timeout=timeout,
        enabled=enabled, auto_threshold=auto, review_threshold=review,
        batch_interval=interval, batch_limit=limit, verified_signature=verified))
    _write(config, updated)
    if changed:
        _append_history(config, auto, review)
    return snapshot(updated, key_store=key_store)


def test_connection(body: dict, *, config: settings_file.PeachConfig | None = None,
                    key_store: ApiKeyStore | None = None,
                    client_factory=None) -> dict[str, object]:
    if not isinstance(body, dict):
        raise TypeError("AI filename guess test body must be an object")
    config = config or settings_file.load_config()
    raw = config.ai_filename_guess
    provider, endpoint, model = _effective(raw)
    provider = _text(body, "provider", provider).lower()
    endpoint = _text(body, "endpoint", endpoint)
    model = _text(body, "model", model)
    timeout = _integer(body, "timeout", int(raw.timeout))
    _validate(provider, endpoint, model, timeout, False,
              float(raw.auto_threshold), float(raw.review_threshold),
              int(raw.batch_interval), int(raw.batch_limit))
    if not endpoint:
        raise _error("api.configuration.aiFilenameGuess.endpointRequired")

    store = key_store if key_store is not None else _default_store()
    api_key = body.get("api_key")
    if api_key is not None and not isinstance(api_key, str):
        raise _error("api.configuration.aiFilenameGuess.fieldNotText", field="api_key")
    new_key = str(api_key or "").strip()
    key = new_key or None
    if new_key and store is None:
        raise CredentialStoreUnavailable()
    if key is None:
        if store is None:
            raise CredentialStoreUnavailable()
        try:
            key = store.load(provider=provider)
        except CredentialStoreUnavailable:
            raise
    if not key:
        raise _error("api.configuration.aiFilenameGuess.keyRequired")

    client = (client_factory(GuessClientConfig(provider=provider, endpoint=endpoint,
                                               model=model, timeout=float(timeout)), key)
              if client_factory is not None else
              FilenameGuessClient(GuessClientConfig(provider=provider, endpoint=endpoint,
                                                    model=model, timeout=float(timeout)),
                                  key))
    try:
        content = client.complete(TEST_FILENAME, format_retry=False)
        parse_guess(content)
    except GuessApiError as error:
        raise _error(f"api.configuration.aiFilenameGuess.test.{error.kind}") from None
    except InvalidGuessResponse:
        raise _error("api.configuration.aiFilenameGuess.test.invalid_api_response") from None

    if new_key:
        if store is None:
            raise CredentialStoreUnavailable()
        store.save(new_key, provider=provider)
    signature = _signature(provider, endpoint, model)
    updated = replace(config, ai_filename_guess=replace(
        raw, verified_signature=signature))
    _write(config, updated)
    # Report the tested coordinates even before the form is saved, so the page can
    # unlock the switch for those values. Persisting only the signature keeps this
    # action from silently changing the saved endpoint or model.
    view = replace(updated, ai_filename_guess=replace(
        updated.ai_filename_guess, provider=provider, endpoint=endpoint, model=model))
    return snapshot(view, key_store=key_store)


def _write(config: settings_file.PeachConfig, updated: settings_file.PeachConfig) -> None:
    try:
        with FileLock(str(config.path.with_suffix(".lock")), timeout=0):
            settings_file.write(updated, force=True)
    except Timeout:
        raise _error("api.configuration.aiFilenameGuess.saving") from None
    except OSError as error:
        raise _error("api.configuration.aiFilenameGuess.saveFailed",
                     error=str(error)) from None
    settings_file.reset_cache()


__all__ = [
    "DEFAULT_AUTO_THRESHOLD",
    "DEFAULT_BATCH_INTERVAL",
    "DEFAULT_BATCH_LIMIT",
    "DEFAULT_REVIEW_THRESHOLD",
    "MAX_BATCH_LIMIT",
    "MIN_AUTO_THRESHOLD",
    "save",
    "snapshot",
    "test_connection",
]
