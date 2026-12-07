"""Agent response protocol parsing and the mock requirement analyzer."""
from __future__ import annotations

from app.agents.protocol import embed_context, extract_context, parse_agent_response
from app.llm.adapters.mock import analyze_requirements_text


def test_parse_plain_json() -> None:
    out = parse_agent_response('{"summary": "done", "status": "completed", "actions": []}')
    assert out.error is None and out.result is not None
    assert out.result.status == "completed"


def test_parse_fenced_json_with_prose() -> None:
    text = 'Here you go:\n```json\n{"summary": "x", "status": "continue", "actions": [{"type": "write_file", "path": "a.py", "content": "x = 1"}]}\n```\nthanks'
    out = parse_agent_response(text)
    assert out.result is not None
    assert out.result.actions[0].type == "write_file"


def test_parse_rejects_unknown_actions_but_keeps_others() -> None:
    text = '{"summary": "x", "status": "completed", "actions": [{"type": "format_disk"}, {"type": "remember", "content": "note"}]}'
    out = parse_agent_response(text)
    assert out.result is not None
    assert [a.type for a in out.result.actions] == ["remember"]
    assert out.rejected_actions


def test_parse_invalid() -> None:
    out = parse_agent_response("I cannot produce JSON today")
    assert out.result is None and out.error


def test_context_roundtrip() -> None:
    prompt = "hello\n" + embed_context({"a": 1, "b": ["x"]}) + "\nbye"
    assert extract_context(prompt) == {"a": 1, "b": ["x"]}


def test_requirement_analyzer_does_not_invent() -> None:
    text = "# Shop\n\n## Features\n- Users must be able to log in with email.\n- The system shall export orders as CSV.\n"
    analysis = analyze_requirements_text(text)
    found = [r["title"].lower() for key in ("functional_requirements", "security_requirements", "integrations",
                                            "non_functional_requirements", "business_rules") for r in analysis[key]]
    assert any("log in" in t for t in found) and any("csv" in t for t in found)
    # Only the stated sentences become requirements; nothing else is invented.
    assert {t for t in found} <= {"users must be able to log in with email.", "the system shall export orders as csv."}
    # Unknowns become open questions rather than assumptions.
    assert analysis["open_questions"] and analysis["assumptions"] == []
