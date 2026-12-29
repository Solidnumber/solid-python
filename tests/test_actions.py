"""What the API really answers for actions, and what each action sends."""
from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from solidnumber import ActionError, RateLimitError, SolidClient, ValidationError


def _client(status: int, body: Any, sent: list[Any] | None = None, **headers: str) -> SolidClient:
    def handler(request: httpx.Request) -> httpx.Response:
        if sent is not None:
            sent.append(json.loads(request.content))
        return httpx.Response(status, json=body, headers=headers)

    return SolidClient(api_key="x", _transport=httpx.MockTransport(handler))


def test_refused_action_raises_even_with_http_200() -> None:
    body = {"ok": False, "verb": "v", "error": {"reason": "invalid_arguments", "message": "no"}}
    with pytest.raises(ActionError) as e:
        _client(200, body).deals.won(1, confirm=True)
    assert e.value.code == "invalid_arguments"
    assert e.value.message == "no"


def test_successful_action_returns_the_answer() -> None:
    assert _client(200, {"ok": True, "result": {"id": 5}}).deals.won(1, confirm=True)["ok"] is True


def test_unconfirmed_action_keeps_the_servers_reason() -> None:
    body = {"detail": {"error": "confirmation_required", "message": "pass confirm=true"}}
    with pytest.raises(ValidationError) as e:
        _client(400, body).leads.promote(1)
    assert e.value.code == "confirmation_required"
    assert e.value.message == "pass confirm=true"


def test_validation_list_is_readable() -> None:
    with pytest.raises(ValidationError) as e:
        _client(422, {"detail": [{"loc": ["query", "limit"], "msg": "not a number"}]}).contacts.list()
    assert e.value.message == "not a number"


def test_retry_after_header_is_read() -> None:
    with pytest.raises(RateLimitError) as e:
        _client(429, {"detail": "slow down"}, **{"Retry-After": "7"}).contacts.list()
    assert e.value.retry_after == 7


def test_kb_and_reschedule_send_current_field_names() -> None:
    sent: list[Any] = []
    c = _client(200, {"ok": True}, sent)
    c.kb.create(title="t", content="c", confirm=True)
    c.kb.update(9, title="t", confirm=True)
    c.appointments.reschedule(3, new_start_time="2027-01-01T09:00:00", confirm=True)
    assert set(sent[0]["args"]) == {"title", "content", "category", "ai_customer_visible"}
    assert sent[1]["args"] == {"entry_id": 9, "title": "t"}
    assert sent[2]["args"] == {"appointment_id": 3, "new_start_time": "2027-01-01T09:00:00"}
