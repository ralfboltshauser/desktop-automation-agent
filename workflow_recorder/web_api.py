"""Local FastAPI service: record workflows, list sessions, run browser-use."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import queue
import threading
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from workflow_recorder.pipeline_runner import (
	analyze_session,
	run_browser_agent_task_sync,
	workflow_json_to_agent_prompt,
)
from workflow_recorder.session import RecordingSession

load_dotenv()


def get_sessions_root() -> Path:
	p = Path(os.environ.get("WORKFLOW_SESSIONS_ROOT", str(Path.cwd() / "sessions"))).resolve()
	p.mkdir(parents=True, exist_ok=True)
	return p


_recording_lock = threading.Lock()
_recording_session: RecordingSession | None = None
_recording_id: str | None = None

_analyzing_lock = threading.Lock()
_analyzing_session_id: str | None = None

_run_lock = threading.Lock()
_run_by_session: dict[str, dict[str, Any]] = {}
# Authoritative lookup for log streaming (run_id is globally unique).
_runs_by_id: dict[str, dict[str, Any]] = {}

# Sentinel placed on the per-run log queue when the browser agent thread finishes.
_LOG_SENTINEL = object()


class _QueueLogHandler(logging.Handler):
	"""Push log records into a thread-safe queue (drops oldest lines when full)."""

	def __init__(self, q: queue.Queue[Any]) -> None:
		super().__init__(level=logging.INFO)
		self._q = q
		self.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))

	def emit(self, record: logging.LogRecord) -> None:
		try:
			msg = self.format(record)
			while True:
				try:
					self._q.put_nowait(msg)
					return
				except queue.Full:
					try:
						self._q.get_nowait()
					except queue.Empty:
						pass
		except Exception:
			self.handleError(record)


def _attach_run_log_handler(log_queue: queue.Queue[Any]) -> tuple[_QueueLogHandler, list[logging.Logger]]:
	handler = _QueueLogHandler(log_queue)
	loggers: list[logging.Logger] = []
	for name in ("browser_use", "httpx", "openai", "cdp_use"):
		lg = logging.getLogger(name)
		lg.addHandler(handler)
		if lg.level > logging.INFO:
			lg.setLevel(logging.INFO)
		loggers.append(lg)
	return handler, loggers


def _detach_run_log_handler(handler: logging.Handler, loggers: list[logging.Logger]) -> None:
	for lg in loggers:
		try:
			lg.removeHandler(handler)
		except ValueError:
			pass


def _sanitize_run_row(row: dict[str, Any]) -> dict[str, Any]:
	"""Strip non-JSON fields (e.g. log queues) for API responses."""
	return {k: v for k, v in row.items() if k != "log_queue"}


app = FastAPI(title="Workflow Recorder API", version="0.1.0")
app.add_middleware(
	CORSMiddleware,
	allow_origins=[
		"http://127.0.0.1:3000",
		"http://localhost:3000",
	],
	allow_credentials=True,
	allow_methods=["*"],
	allow_headers=["*"],
)


class RecordStartResponse(BaseModel):
	sessionId: str
	phase: str


class RecordStopResponse(BaseModel):
	sessionId: str
	phase: str


class SessionSummary(BaseModel):
	id: str
	title: str
	summary: str | None
	createdAt: str


class SessionDetail(BaseModel):
	id: str
	title: str | None
	summary: str | None
	createdAt: str
	phase: str
	errorMessage: str | None = None
	lastRun: dict[str, Any] | None = None


class RunResponse(BaseModel):
	runId: str
	sessionId: str
	status: str


class RunDetail(BaseModel):
	runId: str
	sessionId: str
	status: str
	error: str | None = None


def _parse_session_stamp(name: str) -> datetime | None:
	try:
		return datetime.strptime(name, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
	except ValueError:
		return None


@app.get("/api/health")
def health() -> dict[str, str]:
	return {"status": "ok"}


@app.get("/api/sessions", response_model=list[SessionSummary])
def list_sessions() -> list[SessionSummary]:
	root = get_sessions_root()
	out: list[SessionSummary] = []
	for p in sorted(root.iterdir(), key=lambda x: x.name, reverse=True):
		if not p.is_dir():
			continue
		wf = p / "workflow.json"
		if not wf.is_file():
			continue
		try:
			data = json.loads(wf.read_text(encoding="utf-8"))
		except json.JSONDecodeError:
			continue
		title = (data.get("title") or p.name).strip()
		summary = data.get("summary")
		if isinstance(summary, str):
			summary = summary.strip() or None
		else:
			summary = None
		stamp = _parse_session_stamp(p.name)
		created = stamp.isoformat() if stamp else p.name
		out.append(SessionSummary(id=p.name, title=title, summary=summary, createdAt=created))
	return out


@app.get("/api/sessions/{session_id}", response_model=SessionDetail)
def get_session(session_id: str) -> SessionDetail:
	root = get_sessions_root()
	path = root / session_id
	if not path.is_dir():
		raise HTTPException(status_code=404, detail="Session not found")

	wf_path = path / "workflow.json"
	err_path = path / "analyze_error.txt"
	title: str | None = None
	summary: str | None = None
	if wf_path.is_file():
		try:
			wf = json.loads(wf_path.read_text(encoding="utf-8"))
			title = (wf.get("title") or session_id).strip()
			summary = wf.get("summary")
			if isinstance(summary, str):
				summary = summary.strip() or None
		except json.JSONDecodeError:
			title = session_id

	stamp = _parse_session_stamp(session_id)
	created = stamp.isoformat() if stamp else session_id

	phase = "unknown"
	err_msg: str | None = None
	with _recording_lock:
		recording = _recording_session is not None and _recording_id == session_id
	with _analyzing_lock:
		analyzing = _analyzing_session_id == session_id

	if recording:
		phase = "recording"
	elif wf_path.is_file():
		phase = "ready"
	elif err_path.is_file():
		phase = "error"
		err_msg = err_path.read_text(encoding="utf-8")[:8000]
	elif analyzing:
		phase = "analyzing"
	else:
		phase = "incomplete"

	with _run_lock:
		last = _run_by_session.get(session_id)
		last_public = _sanitize_run_row(last) if last else None

	return SessionDetail(
		id=session_id,
		title=title or session_id,
		summary=summary,
		createdAt=created,
		phase=phase,
		errorMessage=err_msg,
		lastRun=last_public,
	)


@app.get("/api/record/status")
def record_status() -> dict[str, Any]:
	with _recording_lock:
		if _recording_session is None:
			return {"phase": "idle", "sessionId": None}
		return {"phase": "recording", "sessionId": _recording_id}


@app.post("/api/record/start", response_model=RecordStartResponse)
def record_start() -> RecordStartResponse:
	global _recording_session, _recording_id
	with _recording_lock:
		if _recording_session is not None:
			raise HTTPException(status_code=409, detail="Already recording")
		session = RecordingSession(get_sessions_root(), lambda: None)
		session_dir = session.start()
		_recording_session = session
		_recording_id = session_dir.name
	return RecordStartResponse(sessionId=_recording_id, phase="recording")


def _analyze_thread(session_dir_str: str, info: dict[str, object]) -> None:
	global _analyzing_session_id

	sdir = Path(session_dir_str)
	err = analyze_session(info)
	err_path = sdir / "analyze_error.txt"
	if err:
		err_path.write_text(err, encoding="utf-8")
	else:
		err_path.unlink(missing_ok=True)
	with _analyzing_lock:
		if _analyzing_session_id == sdir.name:
			_analyzing_session_id = None


@app.post("/api/record/stop", response_model=RecordStopResponse)
def record_stop() -> RecordStopResponse:
	global _recording_session, _recording_id, _analyzing_session_id
	with _recording_lock:
		if _recording_session is None:
			raise HTTPException(status_code=400, detail="Not recording")
		sess = _recording_session
		sid = _recording_id
		_recording_session = None
		_recording_id = None
	info = sess.stop()
	if not sid:
		raise HTTPException(status_code=500, detail="Lost session id")
	with _analyzing_lock:
		if _analyzing_session_id is not None:
			raise HTTPException(status_code=409, detail="Analysis already in progress")
		_analyzing_session_id = sid
	t = threading.Thread(target=_analyze_thread, args=(str(info.get("session_dir") or ""), info), daemon=True)
	t.start()
	return RecordStopResponse(sessionId=sid, phase="analyzing")


def _queue_get_timeout(q: queue.Queue[Any], timeout: float) -> Any | None:
	try:
		return q.get(timeout=timeout)
	except queue.Empty:
		return None


@app.post("/api/sessions/{session_id}/run", response_model=RunResponse)
def run_workflow(session_id: str) -> RunResponse:
	root = get_sessions_root()
	path = root / session_id / "workflow.json"
	if not path.is_file():
		raise HTTPException(status_code=404, detail="workflow.json not found (session not ready)")

	try:
		workflow = json.loads(path.read_text(encoding="utf-8"))
	except json.JSONDecodeError as e:
		raise HTTPException(status_code=400, detail=f"Invalid workflow.json: {e}") from e

	task = workflow_json_to_agent_prompt(workflow)
	run_id = str(uuid.uuid4())
	log_queue: queue.Queue[Any] = queue.Queue(maxsize=4000)

	def work() -> None:
		handler: logging.Handler | None = None
		loggers: list[logging.Logger] = []
		try:
			handler, loggers = _attach_run_log_handler(log_queue)
			run_browser_agent_task_sync(task)
			_sync_run_status(session_id, run_id, "done", None)
		except Exception as e:  # pragma: no cover
			_sync_run_status(session_id, run_id, "error", str(e))
		finally:
			if handler is not None:
				_detach_run_log_handler(handler, loggers)
			# Signal stream consumers only after status is finalized (see _sse_log_events_from_queue).
			try:
				log_queue.put_nowait(_LOG_SENTINEL)
			except queue.Full:
				pass

	with _run_lock:
		prev = _run_by_session.get(session_id)
		if prev and prev.get("status") == "running":
			raise HTTPException(status_code=409, detail="A run is already in progress for this session")
		if prev and prev.get("runId"):
			_runs_by_id.pop(str(prev["runId"]), None)
		_runs_by_id[run_id] = {
			"session_id": session_id,
			"log_queue": log_queue,
			"status": "running",
			"error": None,
		}
		_run_by_session[session_id] = {
			"runId": run_id,
			"status": "running",
			"error": None,
			"log_queue": log_queue,
		}

	threading.Thread(target=work, daemon=True).start()
	return RunResponse(runId=run_id, sessionId=session_id, status="started")


def _sync_run_status(session_id: str, run_id: str, status: str, error: str | None) -> None:
	with _run_lock:
		row = _run_by_session.get(session_id)
		if row and row.get("runId") == run_id:
			row["status"] = status
			row["error"] = error
		meta = _runs_by_id.get(run_id)
		if meta and meta.get("session_id") == session_id:
			meta["status"] = status
			meta["error"] = error


async def _sse_log_events_from_queue(q: queue.Queue[Any], run_id: str) -> AsyncIterator[bytes]:
	"""Yield Server-Sent Event frames for browser-use logs (queue captured under lock before stream starts)."""
	while True:
		line: Any | None = await asyncio.to_thread(_queue_get_timeout, q, 0.4)
		if line is _LOG_SENTINEL:
			with _run_lock:
				meta = _runs_by_id.get(run_id, {})
				st = meta.get("status", "unknown")
				err = meta.get("error")
			payload = json.dumps({"type": "end", "status": st, "error": err})
			yield f"data: {payload}\n\n".encode()
			break
		if line is not None:
			payload = json.dumps({"type": "log", "line": str(line)})
			yield f"data: {payload}\n\n".encode()


@app.get("/api/browser-run/log-stream")
async def stream_browser_run_logs(
	session_id: str = Query(..., description="Workflow session folder id"),
	run_id: str = Query(..., description="Run UUID returned from POST /api/sessions/{id}/run"),
) -> StreamingResponse:
	"""SSE log stream (query params avoid path-prefix clashes with `/api/sessions/{id}/runs/{id}`)."""
	with _run_lock:
		meta = _runs_by_id.get(run_id)
		if not meta or meta.get("session_id") != session_id:
			raise HTTPException(status_code=404, detail="Run not found for this session_id")
		q = meta.get("log_queue")
		if not isinstance(q, queue.Queue):
			raise HTTPException(status_code=404, detail="No active log buffer for this run")
	return StreamingResponse(
		_sse_log_events_from_queue(q, run_id),
		media_type="text/event-stream",
		headers={
			"Cache-Control": "no-cache",
			"Connection": "keep-alive",
			"X-Accel-Buffering": "no",
		},
	)


@app.get("/api/sessions/{session_id}/runs/{run_id}", response_model=RunDetail)
def get_run(session_id: str, run_id: str) -> RunDetail:
	with _run_lock:
		row = _run_by_session.get(session_id)
	if not row or row.get("runId") != run_id:
		raise HTTPException(status_code=404, detail="Run not found")
	return RunDetail(
		runId=run_id,
		sessionId=session_id,
		status=row.get("status", "unknown"),
		error=row.get("error"),
	)


def main() -> None:
	import uvicorn

	host = os.environ.get("WORKFLOW_API_HOST", "127.0.0.1")
	port = int(os.environ.get("WORKFLOW_API_PORT", "8787"))
	uvicorn.run("workflow_recorder.web_api:app", host=host, port=port, reload=False)
