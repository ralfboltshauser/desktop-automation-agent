"""Tests for workflow_json_to_agent_prompt."""

from __future__ import annotations

import json
from pathlib import Path

from workflow_recorder.pipeline_runner import workflow_json_to_agent_prompt


def test_workflow_json_to_agent_prompt_contains_title_steps_and_rules() -> None:
	raw = Path("sessions/20260423T122534Z/workflow.json")
	if not raw.is_file():
		# CI or fresh clone without sessions
		wf = {
			"title": "Test Workflow",
			"steps": [
				{"order": 1, "action": "Open App", "details": "Go there"},
				{"order": 2, "action": "Done", "details": ""},
			],
			"data": {"email_subject": "subj", "email_body": "body line"},
		}
	else:
		wf = json.loads(raw.read_text(encoding="utf-8"))
	text = workflow_json_to_agent_prompt(wf)
	assert "Workflow:" in text
	assert "Follow these steps in order:" in text
	assert "do not invent" in text.lower() or "Do not invent" in text
	if wf.get("data", {}).get("email_subject"):
		assert str(wf["data"]["email_subject"]) in text


def test_workflow_json_to_agent_prompt_sorts_steps() -> None:
	wf = {
		"title": "Ordered",
		"steps": [
			{"order": 2, "action": "Second", "details": "b"},
			{"order": 1, "action": "First", "details": "a"},
		],
		"data": {},
	}
	text = workflow_json_to_agent_prompt(wf)
	i1 = text.index("1) First")
	i2 = text.index("2) Second")
	assert i1 < i2
