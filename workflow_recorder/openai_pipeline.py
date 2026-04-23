from __future__ import annotations

import base64
import io
import json
from pathlib import Path
from typing import Any

from openai import OpenAI
from PIL import Image

from workflow_recorder.json_extract import extract_json_object


def transcribe_audio(client: OpenAI, wav_path: Path) -> str:
    with wav_path.open("rb") as audio_file:
        tr = client.audio.transcriptions.create(model="whisper-1", file=audio_file)
    return (tr.text or "").strip()


def _resize_for_api(path: Path, max_side: int = 1024) -> bytes:
    img = Image.open(path).convert("RGB")
    w, h = img.size
    scale = min(1.0, max_side / max(w, h))
    if scale < 1.0:
        img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)

    bio = io.BytesIO()
    img.save(bio, format="JPEG", quality=82, optimize=True)
    return bio.getvalue()


def _select_click_images(session_dir: Path, clicks: list[dict[str, Any]], max_images: int) -> list[tuple[dict[str, Any], Path]]:
    pairs: list[tuple[dict[str, Any], Path]] = []
    for c in sorted(clicks, key=lambda x: x.get("index", 0)):
        rel = c.get("image")
        if not rel:
            continue
        p = session_dir / rel
        if p.is_file():
            pairs.append((c, p))
    if len(pairs) <= max_images:
        return pairs
    step = len(pairs) / max_images
    chosen: list[tuple[dict[str, Any], Path]] = []
    for i in range(max_images):
        chosen.append(pairs[int(i * step)])
    return chosen


def synthesize_workflow(
    client: OpenAI,
    *,
    session_dir: Path,
    transcript: str,
    clicks: list[dict[str, Any]],
    model: str = "gpt-4o-mini",
    max_images: int = 16,
) -> tuple[dict[str, Any] | None, str]:
    """Send transcript + screenshots to the chat model; return parsed JSON (or None) and raw text."""
    pairs = _select_click_images(session_dir, clicks, max_images)
    content: list[dict[str, Any]] = [
        {
            "type": "text",
            "text": (
                "You are given a voice narration transcript (what the user said while working) "
                "and a time-ordered set of desktop screenshots taken on each left mouse click. "
                "Infer the concrete workflow the user performed. "
                "Respond with a single JSON object ONLY (no markdown), with keys:\n"
                "- title: short name\n"
                "- summary: one paragraph\n"
                "- steps: array of {order, action, details} where action is imperative (e.g. 'Open Settings')\n"
                "- data: optional object with extra structured facts (urls, field names, etc.)\n"
                "- limitations: what you could not verify from the images/audio\n\n"
                f"TRANSCRIPT:\n{transcript or '[empty]'}\n\n"
                "Each following image is labeled with its click index and offset in ms from session start."
            ),
        }
    ]
    for c, path in pairs:
        jpeg = _resize_for_api(path)
        b64 = base64.b64encode(jpeg).decode("ascii")
        label = f"click index={c.get('index')} t={c.get('t_offset_ms')}ms path={c.get('image')}"
        content.append({"type": "text", "text": label})
        content.append(
            {
                "type": "image_url",
                "image_url": {"url": f"data:image/jpeg;base64,{b64}"},
            }
        )

    resp = client.chat.completions.create(
        model=model,
        messages=[
            {
                "role": "system",
                "content": "You output only valid minified JSON objects for workflow specs.",
            },
            {"role": "user", "content": content},
        ],
        temperature=0.2,
    )
    raw = (resp.choices[0].message.content or "").strip()
    parsed = extract_json_object(raw)
    return parsed, raw


def write_outputs(session_dir: Path, transcript: str, workflow: dict[str, Any] | None, raw_llm: str) -> None:
    (session_dir / "transcript.txt").write_text(transcript + ("\n" if transcript else ""), encoding="utf-8")
    (session_dir / "workflow_raw.txt").write_text(raw_llm + ("\n" if raw_llm else ""), encoding="utf-8")
    if workflow is not None:
        (session_dir / "workflow.json").write_text(json.dumps(workflow, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        steps = workflow.get("steps") or []
        lines = [f"# {workflow.get('title', 'Workflow')}", "", workflow.get("summary", "").strip(), "", "## Steps", ""]
        for s in steps:
            if isinstance(s, dict):
                lines.append(f"{s.get('order', '?')}. **{s.get('action', '')}** — {s.get('details', '')}")
            else:
                lines.append(f"- {s}")
        (session_dir / "workflow.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
