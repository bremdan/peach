"""Endpoints for the AI filename guess pending list and manual batch rerun.

The pending set is the existing library `pending` collection: videos registered but not
yet finished by collection. A batch call still sends exactly one filename per request.
The batch engine owns serial calls, the configured interval, cancellation and the stop
on rate limiting; this module only loads the pending rows and shapes the response.
"""
from __future__ import annotations

from . import settings_file
from .ai_filename_guess import PROMPT_VERSION, FilenameGuessStore
from .ai_filename_guess_batch import FilenameGuessBatch, needs_guess
from .ai_filename_guess_client import FilenameGuessClient, GuessClientConfig
from .ai_filename_guess_credentials import ApiKeyStore, CredentialStoreUnavailable
from .ai_filename_guess_service import FilenameGuessService
from .library_new_assets import pending
from .user_messages import UserValueError
from .web_state import WebContract


def _names(contract: WebContract, asset_ids) -> list[tuple[int, str]]:
    ordered = [int(value) for value in asset_ids]
    found: dict[int, str] = {}
    with contract.database.read_connection() as connection:
        for offset in range(0, len(ordered), 900):
            chunk = ordered[offset:offset + 900]
            rows = connection.execute(
                "SELECT id,name FROM asset WHERE id IN ("
                + ",".join("?" for _ in chunk) + ") ORDER BY id", chunk).fetchall()
            found.update({int(row["id"]): str(row["name"] or "") for row in rows})
    return [(asset_id, found[asset_id]) for asset_id in ordered if asset_id in found]


def _coordinates(config) -> tuple[str, str]:
    settings = GuessClientConfig.from_settings(config)
    return settings.provider, settings.model


def _pending_rows(contract: WebContract) -> list[tuple[int, str]]:
    ids = pending(contract.db_path)
    if not ids:
        return []
    return _names(contract, ids)


def _eligible(rows, store: FilenameGuessStore, provider: str, model: str) -> list[tuple[int, str]]:
    return [row for row in rows
            if needs_guess(store, row[0], row[1], provider=provider, model=model,
                           prompt_version=PROMPT_VERSION)]


def _batch(contract: WebContract) -> FilenameGuessBatch:
    job = getattr(contract, "ai_filename_guess_batch", None)
    if job is None:
        job = FilenameGuessBatch()
        contract.ai_filename_guess_batch = job
    return job


def _service(config, database, *, key_store=None, client_factory=None) -> FilenameGuessService:
    raw = config.ai_filename_guess
    if not bool(getattr(raw, "enabled", False)):
        raise UserValueError("api.aiFilenameGuessBatch.disabled")
    settings = GuessClientConfig.from_settings(config)
    if not settings.configured:
        raise UserValueError("api.aiFilenameGuessBatch.notConfigured")
    try:
        settings.validate()
    except ValueError:
        raise UserValueError("api.aiFilenameGuessBatch.notConfigured") from None
    try:
        store = key_store if key_store is not None else ApiKeyStore()
        key = store.load(provider=settings.provider)
    except CredentialStoreUnavailable:
        raise UserValueError("errors.aiFilenameGuess.credentialStoreUnavailable") from None
    if not key:
        raise UserValueError("api.aiFilenameGuessBatch.keyMissing")
    client = (client_factory(settings, key) if client_factory is not None
              else FilenameGuessClient(settings, key))
    return FilenameGuessService(
        client, FilenameGuessStore(database), provider=settings.provider,
        model=settings.model,
        auto_threshold=float(getattr(raw, "auto_threshold", 0.8)),
        review_threshold=float(getattr(raw, "review_threshold", 0.4)))


def q_ai_filename_guess_batch(contract: WebContract, _args) -> dict[str, object]:
    """Return the pending list, the batch settings and the current batch snapshot."""
    config = settings_file.active()
    raw = config.ai_filename_guess
    provider, model = _coordinates(config)
    store = FilenameGuessStore(contract.database)
    rows = _pending_rows(contract)
    eligible = _eligible(rows, store, provider, model)
    limit = int(raw.batch_limit)
    return {
        "total": len(eligible),
        "pending_total": len(rows),
        "items": [{"asset_id": row[0], "name": row[1]} for row in eligible[:limit]],
        "limit": limit,
        "interval": int(raw.batch_interval),
        "batch": _batch(contract).snapshot(),
    }


def w_ai_filename_guess_batch(contract: WebContract, body) -> dict[str, object]:
    """Start a manual batch, or cancel the running one's remaining calls."""
    if not isinstance(body, dict):
        raise UserValueError("api.aiFilenameGuessBatch.invalidRequest")
    action = str(body.get("action") or "")
    job = _batch(contract)
    if action == "cancel":
        batch_id = body.get("batch_id")
        snapshot = job.cancel(str(batch_id) if batch_id else None)
        return {"ok": True, "batch": snapshot}
    if action != "start":
        raise UserValueError("api.aiFilenameGuessBatch.invalidAction")
    if job.running():
        return {"ok": True, "batch": job.snapshot()}

    config = settings_file.active()
    raw = config.ai_filename_guess
    store = FilenameGuessStore(contract.database)
    provider, model = _coordinates(config)
    rows = _pending_rows(contract)
    eligible = _eligible(rows, store, provider, model)
    service = _service(
        config, contract.database,
        key_store=getattr(contract, "ai_filename_guess_key_store", None),
        client_factory=getattr(contract, "ai_filename_guess_client_factory", None))
    snapshot = job.start(
        service, eligible, interval=float(raw.batch_interval),
        limit=int(raw.batch_limit), pending_total=len(rows))
    return {
        "ok": True,
        "total": len(eligible),
        "pending_total": len(rows),
        "batch": snapshot,
    }


__all__ = ["q_ai_filename_guess_batch", "w_ai_filename_guess_batch"]
