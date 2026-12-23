"""The Claude path, exercised through the real SDK with a mocked HTTP transport.

Checks what leaves the machine (no roll numbers, names, emails) and that the
structured reply is parsed, validated and mapped back to real data.
"""
import json

import anthropic
import httpx2 as httpx  # the Anthropic SDK 2.x HTTP client
import pytest

from app.agent import llm
from app.config import get_settings

DATE, SESSION = "2027-04-17", "FN"


@pytest.fixture()
def fake_claude(monkeypatch):
    sent: list[dict] = []
    reply: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append({"body": body, "headers": dict(request.headers)})
        return httpx.Response(200, json={
            "id": "msg_test", "type": "message", "role": "assistant", "model": body["model"],
            "content": [{"type": "text", "text": json.dumps(reply["value"])}],
            "stop_reason": "end_turn", "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 10},
        })

    def client():
        return anthropic.Anthropic(api_key="test-key", http_client=httpx.Client(transport=httpx.MockTransport(handler)),
                                   max_retries=0)

    settings = get_settings()
    monkeypatch.setattr(settings, "force_offline_agent", False)
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    monkeypatch.setattr(llm, "_client", client)
    return sent, reply


def test_online_change_is_redacted_and_validated(fake_claude, examcell, demo_regs):
    sent, reply = fake_claude
    reply["value"] = {"action": "cancel_registration", "student_ref": "STUDENT_1", "seats": [], "rule_courses": [],
                      "rule_rooms": [], "summary": "Cancel STUDENT_1"}
    name = next(r["full_name"] for r in demo_regs if r["roll_number"] == "CS005")
    run = examcell.post("/api/agent/runs", json={"text": f"Cancel CS005 ({name}, cs005@example.com), they withdrew",
                                                 "exam_date": DATE, "exam_session": SESSION}).json()
    assert run["status"] == "awaiting_confirmation", run
    assert run["offline"] is False
    assert run["change"]["action"] == "cancel_registration" and run["change"]["roll_number"] == "CS005"
    request = sent[0]["body"]
    wire = json.dumps(request)
    assert "CS005" not in wire and "cs005@example.com" not in wire and name not in wire
    assert request["model"] == get_settings().anthropic_model
    assert "output_config" in request and request["output_config"]["format"]["type"] == "json_schema"
    payload = json.loads(request["messages"][0]["content"])
    assert set(payload) == {"sentence", "rooms", "course_codes"}
    assert "fallbacks" in request  # refusal fallback opted in


def test_online_unknown_room_becomes_a_question(fake_claude, examcell, demo_regs):
    _, reply = fake_claude
    reply["value"] = {"action": "close_room", "room": "999", "seats": [], "rule_courses": [], "rule_rooms": [],
                      "summary": "Close 999"}
    run = examcell.post("/api/agent/runs", json={"text": "Close the big hall", "exam_date": DATE,
                                                 "exam_session": SESSION}).json()
    assert run["status"] == "needs_clarification" and "999" in run["question"]


def test_online_rule(fake_claude, examcell, demo_regs):
    _, reply = fake_claude
    reply["value"] = {"kind": "not_adjacent_courses", "courses": ["NOC-CS01", "NOC-IT01"], "rooms": [],
                      "description": "Java and DBMS students never sit next to each other."}
    r = examcell.post("/api/rules/understand", json={"text": "Java and DBMS students shouldn't sit together"}).json()
    assert r["ok"] and not r["offline"] and r["rule"]["status"] == "pending"


def test_network_failure_falls_back_to_offline(monkeypatch, examcell, demo_regs):
    settings = get_settings()
    monkeypatch.setattr(settings, "force_offline_agent", False)
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")

    def broken(request):
        raise httpx.ConnectError("no internet")

    monkeypatch.setattr(llm, "_client", lambda: anthropic.Anthropic(
        api_key="k", http_client=httpx.Client(transport=httpx.MockTransport(broken)), max_retries=0))
    run = examcell.post("/api/agent/runs", json={"text": "Room 203 has no power", "exam_date": DATE,
                                                 "exam_session": SESSION}).json()
    assert run["status"] == "awaiting_confirmation" and run["offline"] is True
    assert run["change"]["room"] == "203"
