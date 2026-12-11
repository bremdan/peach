"""Item detail endpoints for AI filename guesses and one-click rollback.

The data and service layers come from tickets 1 and 2. This module only shapes
the query for the detail panel and exposes the existing rollback operation. It
does not change tables, scraping behavior, or the prompt.
"""
from __future__ import annotations

import json

from .ai_filename_guess import (
    DEFAULT_MODEL,
    DEFAULT_PROVIDER,
    STATUS_ROLLED_BACK,
    FilenameGuessStore,
    GuessRecord,
    ReviewRecord,
)
from .ai_filename_guess_routing import ROUTE_AUTO
from .ai_filename_guess_service import FilenameGuessService
from .web_catalog import q_item
from .web_state import WebContract


def _payload(value: object) -> object:
    if isinstance(value, (dict, list)):
        return value
    text = str(value or "")
    if not text:
        return {}
    try:
        decoded = json.loads(text)
    except (TypeError, ValueError):
        return {}
    return decoded if isinstance(decoded, (dict, list)) else {}


def _route(value: object) -> dict[str, object]:
    decoded = _payload(value)
    return decoded if isinstance(decoded, dict) else {}


def _parsed(value: object) -> dict[str, object]:
    decoded = _payload(value)
    return decoded if isinstance(decoded, dict) else {}


def _review(review: ReviewRecord | None) -> dict[str, object] | None:
    if review is None:
        return None
    return {
        "id": review.id,
        "status": review.status,
        "note": review.note,
        "updated_at": review.updated_at,
    }


def _can_rollback(record: GuessRecord, review: ReviewRecord | None,
                  auto_ingest: bool) -> bool:
    route = _route(record.route)
    return bool(
        auto_ingest
        and route.get("tier") == ROUTE_AUTO
        and isinstance(route.get("original"), dict)
        and (review is None or review.status != STATUS_ROLLED_BACK)
    )


def _record(record: GuessRecord, review: ReviewRecord | None,
            auto_ingest: bool) -> dict[str, object]:
    parsed = _parsed(record.parsed_result)
    return {
        "id": record.id,
        "filename": record.filename,
        "provider": record.provider,
        "model": record.model,
        "prompt_version": record.prompt_version,
        "created_at": record.created_at,
        "raw_response": record.raw_response,
        "parsed_result": parsed,
        "confidence": record.confidence,
        "basis": str(parsed.get("basis") or ""),
        "route": _route(record.route),
        "review": _review(review),
        "can_rollback": _can_rollback(record, review, auto_ingest),
    }


def q_item_ai_guess(contract: WebContract, args):
    """Return the guess history for one asset, newest first.

    Each item carries the raw response, parsed result, confidence, basis, route,
    and the review decision when one exists. ``auto_ingest`` mirrors the asset
    marker written by the service layer.
    """
    asset_id = int(args["id"])
    store = FilenameGuessStore(contract.database)
    state = store.asset_state(asset_id)
    auto_ingest = bool(state.auto_ingest) if state is not None else False
    reviews = {review.guess_id: review for review in store.reviews_for_asset(asset_id)}
    records = [
        _record(record, reviews.get(record.id), auto_ingest)
        for record in store.for_asset(asset_id)
    ]
    return {
        "asset_id": asset_id,
        "auto_ingest": auto_ingest,
        "records": records,
    }


def w_item_ai_guess_rollback(contract: WebContract, body):
    """Roll back the asset's active automatic ingest and record the action.

    The guess id is optional; without it the newest automatic guess is used,
    matching the service layer's existing behavior.
    """
    asset_id = int(body["id"])
    raw_guess = body.get("guess_id")
    guess_id = None if raw_guess in (None, "") else int(raw_guess)
    store = FilenameGuessStore(contract.database)
    state = store.asset_state(asset_id)
    if state is None or not state.auto_ingest:
        raise ValueError("this asset has no active AI automatic ingest")
    record = store.get(guess_id) if guess_id is not None else None
    service = FilenameGuessService(
        None, store,
        provider=record.provider if record is not None else DEFAULT_PROVIDER,
        model=record.model if record is not None else DEFAULT_MODEL,
    )
    outcome = service.rollback(asset_id, guess_id)
    return {
        "ok": True,
        "asset_id": asset_id,
        "restored": list(outcome.get("restored") or []),
        "item": q_item(contract, asset_id),
    }


__all__ = ["q_item_ai_guess", "w_item_ai_guess_rollback"]
