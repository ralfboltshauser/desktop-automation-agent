"""Shared analysis + browser-agent execution (CLI and HTTP API)."""

from __future__ import annotations

import asyncio
import os
import traceback
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from workflow_recorder.openai_pipeline import synthesize_workflow, transcribe_audio, write_outputs


def workflow_json_to_agent_prompt(workflow: dict[str, Any]) -> str:
	"""Turn a stored workflow.json dict into a natural-language task for browser-use."""
	title = (workflow.get("title") or "Workflow").strip()
	steps = workflow.get("steps") or []
	data = workflow.get("data") if isinstance(workflow.get("data"), dict) else {}

	lines: list[str] = [f"Workflow: {title}.", "", "Follow these steps in order:"]

	def _order_key(s: Any) -> int:
		if isinstance(s, dict) and isinstance(s.get("order"), int):
			return s["order"]
		return 0

	for s in sorted(steps, key=_order_key):
		if not isinstance(s, dict):
			lines.append(f"- {s!r}")
			continue
		order = s.get("order", "?")
		action = (s.get("action") or "").strip()
		details = (s.get("details") or "").strip()
		if details:
			lines.append(f"{order}) {action}: {details}")
		else:
			lines.append(f"{order}) {action}")

	subj = data.get("email_subject")
	body = data.get("email_body")
	if subj is not None or body is not None:
		lines.extend(["", "Email composition rules (when applicable):"])
		if subj is not None:
			lines.append(f"- Subject must be exactly: {subj}")
		if body is not None:
			lines.append(f"- Body must be exactly: {body}")

	lines.extend(
		[
			"",
			"General rules:",
			"- For calendar or meeting flows: open Google Calendar (https://calendar.google.com) in Today view when needed.",
			"- Identify participant emails only from what is visible in the UI; copy to clipboard if easy, otherwise type the exact address into Gmail.",
			"- Open Gmail at https://mail.google.com when composing email.",
			"- If no attendee email is visible, stop and describe what you see—do not invent an address.",
		]
	)
	return "\n".join(lines)


def analyze_session(info: dict[str, object]) -> str | None:
	"""Run Whisper + workflow synthesis. Returns error string or None on success."""
	model = os.environ.get("WORKFLOW_MODEL", "gpt-4o-mini")
	try:
		client = OpenAI()
		session_dir = Path(info["session_dir"]) if info.get("session_dir") else None
		if session_dir is None:
			raise RuntimeError("No session directory after stop.")
		audio_path = Path(info["audio_path"]) if info.get("audio_path") else None
		transcript = ""
		if audio_path and audio_path.is_file() and audio_path.stat().st_size > 256:
			try:
				transcript = transcribe_audio(client, audio_path)
			except Exception as exc:  # pragma: no cover - network
				transcript = f"[transcription failed: {exc}]"
		clicks = list(info.get("clicks") or [])
		parsed, raw = synthesize_workflow(
			client,
			session_dir=session_dir,
			transcript=transcript,
			clicks=clicks,
			model=model,
		)
		write_outputs(session_dir, transcript, parsed, raw)
		return None
	except Exception as exc:  # pragma: no cover - runtime
		return f"{exc}\n\n{traceback.format_exc()}"


async def run_browser_agent_task(task: str) -> None:
	"""Run browser-use Agent once (requires OPENAI_API_KEY and Chrome env)."""
	from browser_use import Agent, ChatOpenAI

	from workflow_recorder.browser_use_chrome import (
		build_browser_from_env,
		load_application_env,
		require_openai_api_key,
	)

	load_application_env()
	api_key = require_openai_api_key()
	model = (os.environ.get("OPENAI_MODEL") or "gpt-4o-mini").strip()
	llm = ChatOpenAI(model=model, api_key=api_key)
	browser = build_browser_from_env()
	agent = Agent(task=task, llm=llm, browser=browser)
	await agent.run()


def run_browser_agent_task_sync(task: str) -> None:
	"""Blocking wrapper for use from worker threads."""
	asyncio.run(run_browser_agent_task(task))
