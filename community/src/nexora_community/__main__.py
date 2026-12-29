"""CLI entrypoint for Nexora Community AI Personas."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import activity


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="nexora_community", description="Nexora Community AI Personas CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sync = sub.add_parser("sync-activity", help="Generate Bot Hub activity JSON files from roster and events.jsonl")
    sync.add_argument("--roster", type=Path)
    sync.add_argument("--sessions", type=Path)
    sync.add_argument("--events", type=Path)
    sync.add_argument("--activity", type=Path)
    sync.add_argument("--days", type=int, default=14)

    rot = sub.add_parser("rotation", help="Run scheduled or manual PROD persona rotation")
    rot.add_argument("args", nargs=argparse.REMAINDER)

    draft_agy = sub.add_parser("draft-agy", help="Run AGY CLI draft batch")
    draft_agy.add_argument("args", nargs=argparse.REMAINDER)

    sub.add_parser("try-model", help="Ask the model on stdin one question, for Bot Hub")
    sub.add_parser("draft-ollama", help="Run local Ollama draft batch")
    sub.add_parser("prepare", help="Run pilot queue preparation")

    run_cmd = sub.add_parser("runner", help="Run pilot Playwright runner")
    run_cmd.add_argument("args", nargs=argparse.REMAINDER)

    # argparse.REMAINDER rejects a leading option such as `rotation --audit`.
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) > 1 and args[0] in {"rotation", "draft-agy", "runner"} and args[1] != "--":
        args.insert(1, "--")
    opts = parser.parse_args(args)
    if getattr(opts, "args", None) and opts.args[0] == "--":
        opts.args = opts.args[1:]
    if opts.command == "sync-activity":
        result = activity.sync_activity(
            roster_path=opts.roster,
            sessions_dir=opts.sessions,
            events_path=opts.events,
            activity_dir=opts.activity,
            days=opts.days,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if opts.command == "rotation":
        from . import rotation

        sys.argv = ["nexora_community rotation", *opts.args]
        rotation.main()
        return 0
    if opts.command == "draft-agy":
        from . import agy

        return agy.main(opts.args)
    if opts.command == "try-model":
        from . import agy

        return agy.try_model()
    if opts.command == "draft-ollama":
        from . import draft_ollama

        return draft_ollama.main()
    if opts.command == "prepare":
        from . import prepare

        return prepare.main()
    if opts.command == "runner":
        from . import runner

        return runner.main(opts.args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
