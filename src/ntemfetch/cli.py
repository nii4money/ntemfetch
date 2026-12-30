"""Command line:  python main.py add <url> [--connections 8] [--out DIR]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .engine import DownloadEngine, DownloadTask, Status, human_bytes


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="ntemfetch", description="NtemFetch")
    sub = parser.add_subparsers(dest="command")
    add = sub.add_parser("add", help="Download a file from the terminal")
    add.add_argument("url")
    add.add_argument("--out", default=str(Path.home() / "Downloads"))
    add.add_argument("--connections", type=int, default=8)
    add.add_argument("--speed-limit-kbps", type=int, default=0)
    add.add_argument("--sha256", default=None)
    add.add_argument("--no-categories", action="store_true")
    args = parser.parse_args(argv)

    if args.command != "add":
        from .gui import launch
        launch()
        return 0

    last = {"pct": -1}

    def show(task):
        if task.total_bytes:
            pct = int(task.progress * 100)
            if pct != last["pct"]:
                last["pct"] = pct
                print(f"\r{pct:3d}%  {human_bytes(task.downloaded_bytes)} / "
                      f"{human_bytes(task.total_bytes)}  {human_bytes(task.speed_bps)}/s   ",
                      end="", flush=True)

    task = DownloadTask(url=args.url, dest_dir=Path(args.out),
                        connections=args.connections,
                        speed_limit_kbps=args.speed_limit_kbps,
                        sha256=args.sha256, use_categories=not args.no_categories)
    try:
        DownloadEngine(on_update=show).run(task)
    except KeyboardInterrupt:
        task.pause()
        print("\nPaused. Run the same command again to resume.")
        return 130
    print()
    if task.status is Status.COMPLETED:
        print(f"Done: {task.final_path}")
        return 0
    print(f"{task.status.value}: {task.error or ''}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
