from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import Settings
from .workflows import AgentRuntime, print_json


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agent", description="Agentic Protocol CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    review = sub.add_parser("review", help="Review branch changes or commit range")
    review.add_argument("--base", type=str, default=None, help="Base branch for diff (e.g. main)")
    review.add_argument("--range", dest="commit_range", type=str, default=None, help="Commit range (e.g. HEAD~3..HEAD)")

    draft = sub.add_parser("draft", help="Draft issue or pr")
    draft_sub = draft.add_subparsers(dest="kind", required=True)
    for kind in ["issue", "pr"]:
        p = draft_sub.add_parser(kind)
        p.add_argument("--instruction", type=str, default=None)
        p.add_argument("--from-review", action="store_true")

    approve = sub.add_parser("approve", help="Approve or reject pending draft")
    group = approve.add_mutually_exclusive_group(required=True)
    group.add_argument("--yes", action="store_true")
    group.add_argument("--no", action="store_true")

    improve = sub.add_parser("improve", help="Improve existing issue or PR")
    improve_sub = improve.add_subparsers(dest="kind", required=True)
    for kind in ["issue", "pr"]:
        p = improve_sub.add_parser(kind)
        p.add_argument("--number", type=int, required=True)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    try:
        runtime = AgentRuntime(repo_root=Path.cwd(), settings=Settings.from_env())

        if args.command == "review":
            data = runtime.review(base=args.base, commit_range=args.commit_range)
            print("[Planner] Scope validated.")
            print(f"[Planner] Decision: {data['plan']['action']} (risk={data['plan']['risk']})")
            print(f"[Planner] Justification: {data['plan']['reason']}")
            print_json(data)
            return

        if args.command == "draft":
            draft, reflection = runtime.draft(kind=args.kind, instruction=args.instruction, from_review=args.from_review)
            print(f"[Writer] Draft {args.kind.upper()} created.")
            print(f"[Gatekeeper] Reflection verdict: {reflection['verdict']}")
            if reflection["verdict"] == "FAIL":
                print("Revision required.")
            print_json({"draft": draft.to_dict(), "reflection": reflection})

            # Human-in-the-loop gate: require explicit approval before create actions.
            if sys.stdin.isatty():
                while True:
                    answer = input("Approve now? (yes/no): ").strip().lower()
                    if answer in {"yes", "y"}:
                        result = runtime.approve(yes=True)
                        print(f"[Gatekeeper] Creating {result['kind'].upper()}...")
                        print("[Tool] GitHub API call successful.")
                        print_json(result)
                        break
                    if answer in {"no", "n"}:
                        result = runtime.approve(yes=False)
                        print("[Gatekeeper] Draft rejected. No changes made.")
                        print_json(result)
                        break
                    print("Please type 'yes' or 'no'.")
            return

        if args.command == "approve":
            result = runtime.approve(yes=args.yes)
            if result["status"] == "rejected":
                print("[Gatekeeper] Draft rejected. No changes made.")
            else:
                print(f"[Gatekeeper] Creating {result['kind'].upper()}...")
                print("[Tool] GitHub API call successful.")
            print_json(result)
            return

        if args.command == "improve":
            result = runtime.improve(kind=args.kind, number=args.number)
            for c in result["critique"]:
                print(f"[Reviewer] {c}")
            print(f"[Writer] Proposed improved structured version for {args.kind.upper()} #{args.number}.")
            print(f"[Gatekeeper] Reflection verdict: {result['reflection']['verdict']}")
            print_json(result)
            return

        parser.print_help()
    except RuntimeError as exc:
        print(f"[Gatekeeper] ERROR: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
