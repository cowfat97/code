"""JSON CLI for Codex; intentionally performs no external generation or upload."""
from __future__ import annotations

import argparse
import json
import sys

try:
    from plugin_base import BaseError, result_json
except ImportError:
    print(json.dumps({"api_version": 1, "ok": False, "data": None,
                      "error": {"code": "base_missing", "message": "Install plugin-base>=1.0,<2 in this Python 3.11 environment"}}))
    raise SystemExit(1)

from agent.Plugins.video.scripts.video_state import VideoProject


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise BaseError("invalid_arguments", "Invalid CLI arguments; use --help")


def parser():
    main = Parser(description=__doc__)
    main.add_argument("--root", required=True, help="Explicit existing project directory")
    commands = main.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init")
    init.add_argument("--config", required=True, help="Plain JSON path relative to project root")
    commands.add_parser("status")
    commands.add_parser("configure", help="Explicitly accept config edits before any task exists")
    for command in ("record", "shot"):
        commands.add_parser(command).add_argument("--spec", required=True)
    for command in ("approve", "approve-shot"):
        sub = commands.add_parser(command)
        sub.add_argument("--id", required=True)
        sub.add_argument("--version", type=int, required=True)
        sub.add_argument("--reviewer", required=True)
    reserve = commands.add_parser("reserve")
    for flag in ("shot", "request", "evidence", "attempt", "authorization"):
        reserve.add_argument("--" + flag, required=True)
    reserve.add_argument("--retry-of")
    reserve.add_argument("--simulation", action="store_true", help="Marks every result of this task as simulated")
    for command in ("submitted", "observe", "reconcile", "cancel", "attach", "accept", "reject"):
        sub = commands.add_parser(command)
        sub.add_argument("--task", required=True)
        if command == "submitted":
            sub.add_argument("--prompt-id", required=True)
        if command in ("observe", "reconcile"):
            sub.add_argument("--receipt", required=True)
        if command == "attach":
            sub.add_argument("--file", required=True, help="Existing file relative to output_root")
        if command in ("accept", "reject"):
            sub.add_argument("--reviewer", required=True)
    commands.add_parser("index").add_argument("--include-simulated", action="store_true")
    return main


def run(args):
    if sys.version_info[:2] != (3, 11):
        raise BaseError("python_version", "Use Python 3.11 for this video plugin")
    project = VideoProject(args.root)
    if args.command == "init":
        return project.initialize(args.config)
    if args.command == "configure":
        return project.configure()
    data = project.load()
    command = args.command
    if command == "status":
        return data
    if command in ("record", "shot"):
        return getattr(project, command)(project.workspace.read_json(args.spec))
    if command in ("approve", "approve-shot"):
        return getattr(project, command.replace("-", "_"))(args.id, args.version, args.reviewer)
    if command == "reserve":
        return project.reserve(args.shot, args.request, args.evidence, args.attempt,
                               args.authorization, args.simulation, args.retry_of)
    if command == "submitted":
        return project.submitted(args.task, args.prompt_id)
    if command in ("observe", "reconcile"):
        return getattr(project, command)(args.task, project.workspace.read_json(args.receipt))
    if command == "cancel":
        return project.cancel(args.task)
    if command == "attach":
        return project.attach(args.task, args.file)
    if command in ("accept", "reject"):
        return getattr(project, command)(args.task, args.reviewer)
    return project.index(args.include_simulated)


def main():
    try:
        print(result_json(run(parser().parse_args())), end="")
        return 0
    except BaseError as error:
        print(result_json(error=error), end="")
        return 1
    except (KeyError, TypeError, ValueError, RecursionError):
        print(result_json(error=BaseError("invalid_input", "Invalid video state or input fields")), end="")
        return 1


if __name__ == "__main__":
    sys.exit(main())
