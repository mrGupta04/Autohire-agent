from __future__ import annotations

import argparse
import json
from pathlib import Path

from autohire.config import AppConfig
from autohire.integration import HiringOrchestrator


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Autonomous hiring pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    run_once = sub.add_parser("run-once", help="Run one full ACCESS->LEARNING cycle")
    run_once.add_argument("--summary-out", default="data/last_run_summary.json")

    sub.add_parser("run-forever", help="Run continuously with polling interval")
    sub.add_parser("drain-queue-once", help="Process queued jobs once")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    config = AppConfig()
    orchestrator = HiringOrchestrator(config)

    if args.command == "run-once":
        summary = orchestrator.run_once()
        out_path = Path(args.summary_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps(summary, indent=2))
        return

    if args.command == "run-forever":
        orchestrator.run_forever()
        return

    if args.command == "drain-queue-once":
        stats = orchestrator.worker.process_once()
        print(json.dumps(stats, indent=2))
        return

    parser.error(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main()
