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

    sub.add_parser("research", help="Find sources for the owner's topics that have none")
    sub.add_parser("images", help="Draw the pictures of posts that have none")
    trend = sub.add_parser("trends", help="Suggest topics from current trends when an update is due")
    trend.add_argument("--now", action="store_true", help="update even when it is not due")
    sub.add_parser("try-model", help="Ask the model on stdin one question, for Bot Hub")
    run_cmd = sub.add_parser("runner", help="Sign a persona in to Nexora")
    run_cmd.add_argument("args", nargs=argparse.REMAINDER)

    reels_cmd = sub.add_parser("reels", help="Plan, generate, inspect, prune, or publish Community Reels")
    reels_cmd.add_argument("args", nargs=argparse.REMAINDER)

    # argparse.REMAINDER rejects a leading option such as `rotation --audit`.
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) > 1 and args[0] in {"rotation", "runner", "reels"} and args[1] != "--":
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
    if opts.command == "research":
        from . import research

        return research.main()
    if opts.command == "images":
        from . import images

        return images.main()
    if opts.command == "trends":
        from . import trends

        return trends.main(opts.now)
    if opts.command == "try-model":
        from . import agy

        return agy.try_model()
    if opts.command == "runner":
        from . import runner

        return runner.main(opts.args)
    if opts.command == "reels":
        from . import reel_studio

        return reel_studio.main(opts.args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
