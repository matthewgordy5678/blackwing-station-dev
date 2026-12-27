"""Read data-only mode settings. Never execute source commands or import raw dvars."""
import json
import re
from pathlib import Path
import mode_blocks as blocks

ALIASES = {
    "startmoney": "start", "mpstartmoney": "start", "startingpoints": "start",
    "startingcash": "start", "startpoints": "start", "mpmaxmoney": "cap",
    "maxpoints": "cap", "maxmoney": "cap", "pointsperkill": "per_kill",
    "moneyperkill": "per_kill", "killreward": "per_kill", "pointsperround": "per_round",
    "roundreward": "per_round", "headshotbonus": "per_headshot",
    "pointsperheadshot": "per_headshot", "bossreward": "per_boss",
}
WAVES = {"bossinterval": "every", "bosswaveinterval": "every", "firstbosswave": "first",
         "bosscount": "boss_count", "bosshealthpercent": "hp_pct"}
LIMIT = 1024 * 1024


def pairs(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate setting: " + key)
        result[key] = value
    return result


def settings(path):
    path = Path(path)
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT or b"\0" in raw:
        raise ValueError("Choose a UTF-8 text mode file up to 1 MiB.")
    text = raw.decode("utf-8-sig")
    if path.suffix.lower() == ".json":
        doc = json.loads(text, object_pairs_hook=pairs)
        if not isinstance(doc, dict):
            raise ValueError("Select one mode as a JSON object.")
        for k, v in doc.items():
            if k.lower() in ("rules", "settings", "economy", "waves") and isinstance(v, dict):
                for key, value in v.items():
                    yield k + "." + key, value
            else:
                yield k, v
    elif path.suffix.lower() in (".cfg", ".ini"):
        for n, line in enumerate(text.splitlines(), 1):
            line = line.strip()
            if not line or line.startswith(("#", ";", "//", "[")):
                continue
            m = re.fullmatch(r'(?:seta?\s+)?([\w.]+)(?:\s*=\s*|\s+)(.+)', line, re.I)
            if not m:
                yield "line_" + str(n), None
                continue
            value = re.split(r'\s+(?://|#|;)', m[2])[0].strip().strip('"')
            yield m[1], value
    else:
        raise ValueError("Choose JSON, CFG or INI.")


def convert(path, free_id):
    money, waves, skipped = {}, {}, []
    name, extinction = Path(path).stem, False
    for field, value in settings(path):
        key = re.sub("[^a-z0-9]", "", field.lower().split(".")[-1])
        if key in ("name", "modename") and isinstance(value, str):
            name = value
            continue
        if key in ("mode", "gamemode", "template") and value == "extinction":
            extinction = True
            continue
        if key in ALIASES:
            target, dest = money, ALIASES[key]
        elif key in WAVES:
            target, dest = waves, WAVES[key]
        else:
            skipped.append(field)
            continue
        if not re.fullmatch(r"[0-9]{1,9}", str(value)):
            raise ValueError(f"{field} must be a non-negative whole number.")
        if dest in target:
            raise ValueError("Overlapping settings for " + dest)
        target[dest] = int(value)
    name = re.sub(r"[^A-Za-z0-9 _-]", " ", name).strip()[:32] or "Imported Mode"
    rid = free_id("imp_" + re.sub("[^a-z0-9]+", "_", name.lower())[:15])
    if extinction:
        if money or waves:
            raise ValueError("Extinction has separate rewards and waves. Import those separately.")
        rs = blocks.template_ruleset("extinction", rid, name)
    else:
        if not money and not waves:
            raise ValueError("No supported settings. Try startingPoints, pointsPerKill, bossInterval or mode=extinction.")
        if waves and "every" not in waves:
            raise ValueError("Include bossInterval to schedule boss waves.")
        rs = blocks.template_ruleset("purge", rid, name) if waves else blocks.new_ruleset(rid, name)
        if waves:
            waves.setdefault("first", waves["every"])
            rs["blocks"]["waves"].update(waves, no_pickups=False, text="BOSS WAVE")
        if money:
            rs["blocks"]["economy"].update(money, on=True)
        rs["card"]["description"] = "Imported " + ("boss waves" if waves else "economy rules") + "."
    rs["ship"] = False
    problems = blocks.validate_ruleset(rs)
    errors = [msg for level, _, msg in problems if level == "ERROR"]
    if errors:
        raise ValueError("\n".join(errors[:5]))
    details = ["Extinction template"] if extinction else [f"{k} = {v}" for k,v in {**money, **waves}.items()]
    if waves:
        details.append("Boss substitute: Tactical Droid (editable)")
    details.extend(msg for level, _, msg in problems if level == "WARN")
    if skipped:
        details.append(f"Skipped {len(skipped)} settings: " + ", ".join(skipped[:12])[:300])
    return rs, details

