from __future__ import annotations

import argparse
import os
import sys
import threading
from pathlib import Path

from dotenv import load_dotenv

from workflow_recorder.pipeline_runner import analyze_session
from workflow_recorder.session import RecordingSession


def _require_api_key() -> None:
    if not os.environ.get("OPENAI_API_KEY"):
        raise SystemExit("Missing OPENAI_API_KEY. Add it to your environment or a .env file in this project.")


def run_tty() -> None:
    sessions_root = (Path.cwd() / "sessions").resolve()
    sessions_root.mkdir(parents=True, exist_ok=True)

    print("Workflow recorder (terminal mode)")
    print("- Narrate what you do.")
    print("- Each left-click saves a screenshot of that monitor.")
    print()
    input("Press Enter to START recording… ")
    session = RecordingSession(sessions_root, lambda: None)
    session_dir = session.start()
    print(f"\nRecording → {session_dir}\n")
    input("Press Enter to STOP and analyze (Whisper + workflow model)… ")
    info = session.stop()
    print("\nAnalyzing…")
    err = analyze_session(info)
    if err:
        print(err, file=sys.stderr)
        raise SystemExit(1)
    print("\nDone.")
    print("Session:", info.get("session_dir"))
    print("See: transcript.txt, workflow.json, workflow.md")


def run_overlay() -> None:
    import tkinter.messagebox as messagebox

    from workflow_recorder.overlay import RecorderOverlay

    sessions_root = (Path.cwd() / "sessions").resolve()
    sessions_root.mkdir(parents=True, exist_ok=True)

    session_holder: dict[str, RecordingSession | None] = {"current": None}
    overlay_holder: dict[str, RecorderOverlay | None] = {"ui": None}

    def overlay_bounds():
        ui = overlay_holder["ui"]
        return ui.bounds() if ui else None

    def on_start() -> Path:
        session = RecordingSession(sessions_root, overlay_bounds)
        session_holder["current"] = session
        return session.start()

    def on_stop() -> None:
        ui = overlay_holder["ui"]
        session = session_holder["current"]
        if session is None:
            return
        info = session.stop()
        session_holder["current"] = None

        def work() -> None:
            err = analyze_session(info)

            def done() -> None:
                if ui is not None:
                    ui.btn_start.config(state="normal")
                    ui.status.set("Idle — click Start when ready.")
                if err:
                    messagebox.showerror("Workflow recorder", err)
                else:
                    sd = info.get("session_dir", "")
                    messagebox.showinfo(
                        "Workflow recorder",
                        f"Done.\n\nSession:\n{sd}\n\nFiles: transcript.txt, workflow.json, workflow.md",
                    )

            if ui is not None:
                ui.root.after(0, done)

        threading.Thread(target=work, daemon=True).start()

    overlay = RecorderOverlay(on_start=on_start, on_stop=on_stop)
    overlay_holder["ui"] = overlay
    overlay.run()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Record desktop workflows (voice + click screenshots).")
    parser.add_argument(
        "--tty",
        action="store_true",
        help="Use the terminal for start/stop instead of the Tk overlay (useful when Python has no Tk).",
    )
    args = parser.parse_args(argv)

    load_dotenv()
    _require_api_key()

    if args.tty:
        run_tty()
        return

    try:
        import tkinter  # noqa: F401
    except ImportError:
        print("Tkinter is not available in this Python; using terminal mode instead.", file=sys.stderr)
        print("Tip: install Tk for Homebrew Python, e.g. `brew install python-tk@3.12`, or always pass --tty.", file=sys.stderr)
        run_tty()
        return

    run_overlay()


if __name__ == "__main__":
    main()
