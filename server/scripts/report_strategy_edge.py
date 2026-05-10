#!/usr/bin/env python3
"""Print per-strategy paper/live metrics to spot negative contributors.

  cd server && source .venv/bin/activate
  python scripts/report_strategy_edge.py --paper
  python scripts/report_strategy_edge.py --live

See docs/oos-strategy-culling.md
"""

from __future__ import annotations

import argparse
import json
import os
import sys

# Allow `python scripts/foo.py` from server/
_SERVER_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SERVER_ROOT not in sys.path:
    sys.path.insert(0, _SERVER_ROOT)

from config import get_settings  # noqa: E402
from performance import strategy_edge_snapshot  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description="Per-strategy edge report from trade history")
    p.add_argument(
        "--paper",
        action="store_true",
        help="Use paper trades only (recommended before culling)",
    )
    p.add_argument(
        "--live",
        action="store_true",
        help="Use live trades only",
    )
    p.add_argument(
        "--user-id",
        default="",
        help="Override user id (default: DEFAULT_USER_ID from env)",
    )
    args = p.parse_args()
    mode = "paper"
    if args.live and args.paper:
        print("Use only one of --paper or --live", file=sys.stderr)
        sys.exit(2)
    if args.live:
        mode = "live"

    settings = get_settings()
    uid = (args.user_id or "").strip() or settings.default_user_id

    snap = strategy_edge_snapshot(settings, uid, paper_or_live=mode)
    print(json.dumps({"user_id": uid, **snap}, indent=2))


if __name__ == "__main__":
    main()
