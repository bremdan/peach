"""AI filename guess review queue: list pending review guesses and record decisions.

Only pending guesses whose route tier is ``review`` and whose confidence sits between
the review and automatic thresholds enter the queue. Accepting a guess applies the
guessed code, title and performers through the routing module from ticket 2; rejecting
it writes only the review decision. Nothing is written to the asset before a decision.

The data and service interfaces come from tickets 1 and 2. This module changes no
table, prompt, or scraping behavior.
"""
from __future__ import annotations

import json

from .ai_filename_guess import (
    STATUS_ACCEPTED,
    STATUS_MODIFIED_ACCEPTED,
    STATUS_PENDING,
    STATUS_REJECTED,
    FilenameGuessStore,
    GuessRecord,
    ReviewRecord,
)
from .ai_filename_guess_response import (
    AUTO_INGEST_THRESHOLD,
    REVIEW_THRESHOLD,
    GuessResult,
)
from .ai_filename_guess_routing import ROUTE_REVIEW, apply_auto_ingest
from .user_messages import UserValueError
from .web_state import WebContract

_DECISIONS = (STATUS_ACCEPTED, STATUS_MODIFIED_ACCEPTED, STATUS_REJECTED)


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


def _parsed(value: object) -> dict[str, object]:
    decoded = _payload(value)
    return decoded if isinstance(decoded, dict) else {}


def _route(value: object) -> dict[str, object]:
    decoded = _payload(value)
    return decoded if isinstance(decoded, dict) else {}


def _performers(value: object) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _in_queue(record: GuessRecord) -> bool:
    """0.4 <= confidence < 0.8 and routed to review, per the specification."""
    confidence = record.confidence
    if confidence is None:
        return False
    return (REVIEW_THRESHOLD <= float(confidence) < AUTO_INGEST_THRESHOLD
            and _route(record.route).get("tier") == ROUTE_REVIEW)


def _item(record: GuessRecord, review: ReviewRecord, asset: dict[str, object]) -> dict[str, object]:
    parsed = _parsed(record.parsed_result)
    return {
        "guess_id": record.id,
        "review_id": review.id,
        "asset_id": record.asset_id,
        "filename": record.filename,
        "asset_name": str(asset.get("name") or ""),
        "provider": record.provider,
        "model": record.model,
        "prompt_version": record.prompt_version,
        "created_at": record.created_at,
        "confidence": record.confidence,
        "basis": str(parsed.get("basis") or ""),
        "code": parsed.get("code") if isinstance(parsed.get("code"), str) else None,
        "title": parsed.get("title") if isinstance(parsed.get("title"), str) else None,
        "performers": _performers(parsed.get("performers")),
        "review_note": review.note,
    }


def q_ai_filename_guess_review_queue(contract: WebContract, _args) -> dict[str, object]:
    """List pending review guesses, newest first."""
    with contract.database.read_connection() as connection:
        rows = connection.execute(
            "SELECT g.id AS guess_id,g.asset_id,g.filename,g.provider,g.model,"
            "g.prompt_version,g.parsed_result,g.confidence,g.route,g.created_at,"
            "r.id AS review_id,r.status AS review_status,r.note AS review_note,"
            "r.updated_at AS review_updated_at,a.name AS asset_name "
            "FROM ai_filename_guess_review r "
            "JOIN ai_filename_guess g ON g.id=r.guess_id "
            "JOIN asset a ON a.id=g.asset_id "
            "WHERE r.status=? ORDER BY g.created_at DESC,g.id DESC",
            (STATUS_PENDING,)).fetchall()
    items = []
    for row in rows:
        record = _guess(row)
        review = ReviewRecord(
            id=int(row["review_id"]), guess_id=record.id,
            status=str(row["review_status"]), note=str(row["review_note"] or ""),
            updated_at=str(row["review_updated_at"]))
        if _in_queue(record):
            items.append(_item(record, review, {"name": row["asset_name"]}))
    return {"total": len(items), "items": items}


def w_ai_filename_guess_review_decide(contract: WebContract, body) -> dict[str, object]:
    """Record one decision for a pending guess and apply values on acceptance."""
    if not isinstance(body, dict):
        raise UserValueError("api.aiFilenameGuessReview.invalidRequest")
    guess_id = _integer(body.get("guess_id"))
    decision = str(body.get("decision") or "")
    if decision not in _DECISIONS:
        raise UserValueError("api.aiFilenameGuessReview.invalidDecision")
    note = str(body.get("note") or "")
    store = FilenameGuessStore(contract.database)
    record = store.get(guess_id)
    if record is None:
        raise KeyError(f"guess does not exist: {guess_id}")
    review = store.review(guess_id)
    if review is None or review.status != STATUS_PENDING:
        raise UserValueError("api.aiFilenameGuessReview.alreadyDecided")
    if not _in_queue(record):
        raise UserValueError("api.aiFilenameGuessReview.notInQueue")

    if decision == STATUS_REJECTED:
        updated = store.set_review(guess_id, STATUS_REJECTED, note=note)
        return {"ok": True, "guess_id": guess_id, "status": updated.status,
                "written": [], "refused": []}

    parsed = _parsed(record.parsed_result)
    fields = parsed if decision == STATUS_ACCEPTED else _modified_fields(body, parsed)
    result = GuessResult(
        code=_optional_text(fields.get("code")),
        title=_optional_text(fields.get("title")),
        performers=tuple(_text_list(fields.get("performers"))),
        confidence=float(record.confidence or 0.0),
        basis=str(fields.get("basis") or ""),
    )
    with store.ledger.write_transaction() as connection:
        outcome = apply_auto_ingest(
            connection, record.asset_id, result, prompt_version=record.prompt_version)
    updated = store.set_review(guess_id, decision, note=note)
    return {
        "ok": True,
        "guess_id": guess_id,
        "status": updated.status,
        "written": list(outcome.get("written") or []),
        "refused": list(outcome.get("refused") or []),
    }


def _guess(row) -> GuessRecord:
    return GuessRecord(
        id=int(row["guess_id"]),
        asset_id=int(row["asset_id"]),
        filename=str(row["filename"]),
        provider=str(row["provider"]),
        model=str(row["model"]),
        prompt_version=str(row["prompt_version"]),
        raw_response="",
        parsed_result=str(row["parsed_result"] or ""),
        confidence=row["confidence"],
        route=str(row["route"] or ""),
        created_at=str(row["created_at"]),
    )


def _integer(value: object) -> int:
    if isinstance(value, bool) or value in (None, ""):
        raise UserValueError("api.aiFilenameGuessReview.invalidGuessId")
    try:
        return int(value)
    except (TypeError, ValueError) as error:
        raise UserValueError("api.aiFilenameGuessReview.invalidGuessId") from error


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise UserValueError("api.aiFilenameGuessReview.invalidFields")
    return value


def _text_list(value: object) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise UserValueError("api.aiFilenameGuessReview.invalidFields")
    return list(value)


def _modified_fields(body: dict[str, object], parsed: dict[str, object]) -> dict[str, object]:
    fields = dict(parsed)
    if "code" in body:
        fields["code"] = _optional_text(body["code"])
    if "title" in body:
        fields["title"] = _optional_text(body["title"])
    if "performers" in body:
        fields["performers"] = _text_list(body["performers"])
    if "basis" in body:
        fields["basis"] = _optional_text(body["basis"]) or ""
    return fields


__all__ = [
    "q_ai_filename_guess_review_queue",
    "w_ai_filename_guess_review_decide",
]
