"""FastAPI smoke tests with isolated sessions directory."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
	import workflow_recorder.web_api as web_api

	monkeypatch.setattr(web_api, "get_sessions_root", lambda: tmp_path)
	return TestClient(web_api.app)


def test_health(client: TestClient) -> None:
	r = client.get("/api/health")
	assert r.status_code == 200
	assert r.json()["status"] == "ok"


def test_list_sessions_empty(client: TestClient) -> None:
	r = client.get("/api/sessions")
	assert r.status_code == 200
	assert r.json() == []


def test_get_session_404(client: TestClient) -> None:
	r = client.get("/api/sessions/does-not-exist")
	assert r.status_code == 404


def test_log_stream_404_unknown_run(client: TestClient) -> None:
	import uuid

	r = client.get(
		"/api/browser-run/log-stream",
		params={"session_id": "nope", "run_id": str(uuid.uuid4())},
	)
	assert r.status_code == 404
	detail = r.json().get("detail", "")
	if isinstance(detail, list):
		detail = str(detail)
	assert "not found" in str(detail).lower()


def test_log_stream_delivers_sse_when_run_registered(client: TestClient) -> None:
	import queue

	import workflow_recorder.web_api as web_api

	run_id = "00000000-0000-4000-8000-000000000001"
	sid = "20260101T000000Z"
	q: queue.Queue[object] = queue.Queue()
	q.put("INFO browser_use.test hello from test")
	q.put(web_api._LOG_SENTINEL)
	try:
		with web_api._run_lock:
			web_api._runs_by_id[run_id] = {
				"session_id": sid,
				"log_queue": q,
				"status": "done",
				"error": None,
			}
		r = client.get(
			"/api/browser-run/log-stream",
			params={"session_id": sid, "run_id": run_id},
		)
		assert r.status_code == 200
		assert "text/event-stream" in r.headers.get("content-type", "")
		body = r.text
		assert "data:" in body
		assert "hello from test" in body
		assert '"type": "end"' in body or '"type":"end"' in body.replace(" ", "")
	finally:
		with web_api._run_lock:
			web_api._runs_by_id.pop(run_id, None)


def test_list_sessions_with_workflow(client: TestClient, tmp_path: Path) -> None:
	s = tmp_path / "20260101T120000Z"
	s.mkdir()
	(s / "workflow.json").write_text(
		json.dumps({"title": "T", "summary": "S", "steps": []}),
		encoding="utf-8",
	)
	r = client.get("/api/sessions")
	assert r.status_code == 200
	data = r.json()
	assert len(data) == 1
	assert data[0]["title"] == "T"
	assert data[0]["id"] == "20260101T120000Z"
