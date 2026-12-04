"""Private Solo & Co-Op Runtime Session Manager (All 9 supported CoD targets).

Generates validated private/offline session configs (max_players, bot_count, mode, difficulty,
live-edit toggle) without ever launching a game automatically or targeting blocked online titles.
"""
from __future__ import annotations

import argparse
import datetime
import json
from pathlib import Path
import sys

TOOLS = Path(__file__).resolve().parent.parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import cod_targets as CT  # noqa: E402


def build_session_config(
    target: str,
    map_id: str,
    max_players: int = 4,
    bot_count: int = 3,
    mode: str = "outbreak",
    live_edit: bool = False,
) -> dict:
    tid = CT.normalize_cod(target)
    info = CT.detect_cod(tid)
    max_players = max(1, min(int(max_players), 18 if tid in ("cod4", "cod2", "iw4x", "iw5") else 4))
    bot_count = max(0, min(int(bot_count), max(0, max_players - 1)))

    dvars = {
        "bw_mode": mode,
        "bw_bots": str(bot_count),
        "bw_powerups": "1",
        "bw_traps": "1",
        "bw_live_edit": "1" if live_edit else "0",
    }
    return {
        "schema": "blackwing_private_session/1",
        "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "target": tid,
        "target_detected": info.detected,
        "map_id": map_id,
        "session_mode": "solo" if max_players == 1 else "private_coop",
        "max_players": max_players,
        "bot_count": bot_count,
        "live_edit_enabled": bool(live_edit),
        "dvars": dvars,
        "auto_launch": False,
        "note": "Session config generated offline; launch the target game manually after approval.",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Blackwing Private Solo & Co-Op Session Manager")
    ap.add_argument("--target", default="bo7")
    ap.add_argument("--map", required=True)
    ap.add_argument("--players", type=int, default=4)
    ap.add_argument("--bots", type=int, default=3)
    ap.add_argument("--mode", default="outbreak")
    ap.add_argument("--live-edit", action="store_true")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    cfg = build_session_config(args.target, args.map, args.players, args.bots, args.mode, args.live_edit)
    if args.out:
        Path(args.out).write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    print(json.dumps(cfg, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
