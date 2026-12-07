"""Blackwing FX & Lighting Maker - plan core (headless, stdlib only).

This module holds the plan data model, validation and preview for the
Effects & Lighting Maker. It contains NO Tk code so the tests can import it
headless, and it contains NO GSC emission of its own: the only GSC in the
whole maker comes from tools_src/tools/map_mood.py (imported, never copied),
via map_mood.gsc_for().

GROUNDING (repo HEAD b4b3578, tools_src/tools/map_mood.py + map_import.py
mood_zs_gsc, verified 2026-12-01):
  * PROVEN apply path: per-map MOOD presets from data/map_moods.json.
    Emitted fields only: bank, vision, sun, sundir, pfx. map_mood.validate()
    also accepts a preset "wish" dict, but wish keys are NEVER emitted.
    map_import.mood_zs_gsc() wires map_mood.gsc_for() into every pack.
  * NOT in the repo at b4b3578: data/map_moods.json itself (the file the tool
    reads is local workbench data, not committed), any lamp tooling, any
    per-spot effect tooling, any ambience-sound tooling. A repo-wide file
    listing at b4b3578 has zero files matching lamp / ambience / fx_ /
    effect / lighting.
  * Consequence: spots, lamps and ambience in a plan are PLAN-ONLY data.
    This module stores them, validates their shape, and draws them in the
    preview diagram, but it REFUSES to emit GSC for them and labels them
    UNPROVEN everywhere. A future emitter + in-game test is a separate job.

Plan JSON format "blackwing-fx-plan/1":
  {
    "format": "blackwing-fx-plan/1",
    "map_key": "imp_example",
    "preset": "sample_dusk",
    "spots":  [{"id": "spot_1", "x": 0, "y": 0, "effect": "fog",
                "intensity": 0.5}],
    "lamps":  [{"id": "lamp_1", "x": 10, "y": 5, "color": [1.0, 0.9, 0.7],
                "radius": 300}],
    "ambience": {"sound": "amb_example", "volume": 0.8}
  }
Spot / lamp coordinates are PLAN units (an arbitrary top-down sketch grid):
no repo coordinate mapping to game units exists, so the preview never
claims a game position.
"""

import importlib.util
import json
import os
import re

FORMAT = "blackwing-fx-plan/1"

# Fields map_mood.py actually emits, plus the meta keys its validate() reads.
# Anything else in a preset dict is refused by validate_plan().
PRESET_ALLOWED_KEYS = {
    "bank", "vision", "sun", "sundir", "pfx", "title", "wish",
    # 12-01 merge (main PC): the local map_mood.py also emits preset["amb"]
    # (looped BO7 fx + sound aliases round a room, gsc_amb) for the pack keys in
    # amb.keys - the Mustafar preset has one. It is map_mood's own field, so it
    # is allowed here; this maker shows it but does not edit it.
    "amb",
}
PRESET_STATUS_SUFFIX = "_status"   # e.g. "sun_status", read by map_mood.validate()
EMITTED_KEYS = ("bank", "vision", "sun", "sundir", "pfx")

# Effect labels the maker offers for spots. These are PLAN-ONLY descriptive
# labels, not game FX names: no repo source proves any of them as an
# in-game effect. Free text is allowed too; the label is stored as-is.
SPOT_EFFECT_CHOICES = ("fog", "embers", "dust", "rain", "snow",
                       "fireflies", "smoke", "fire", "glow", "spark",
                       "flare", "lightning", "erupt", "spore_burst",
                       "eye_beams", "fire_patch", "loop", "custom")

UNPROVEN_SPOTS = ("plan-only spots: this maker emits no GSC for them. The "
                  "proven per-room fx/sound path is map_mood.py preset 'amb' "
                  "(edited in data\\map_moods.json), not this plan.")
UNPROVEN_LAMPS = ("plan-only lamps: this maker emits no GSC for them "
                  "(map_mood.py amb_lamps reads preset 'amb', not this plan).")
UNPROVEN_AMBIENCE = ("plan-only ambience: this maker emits no GSC for it "
                     "(map_mood.py preset 'amb' is the proven path). "
                     "Note: Kronos sound memory is reported nearly full "
                     "(~2 s free), so even a future emitter may not fit.")


# --------------------------------------------------------------------- map_mood loading
def load_mood_module(path):
    """Import a map_mood.py from an explicit path (the user's tools dir).

    Returns the module, or None if the file cannot be found / imported.
    The module is loaded under a private name so it never shadows a real
    installed map_mood. Raises nothing: a missing module is a normal
    state the UI reports, not a crash.
    """
    if not path or not os.path.isfile(path):
        return None
    try:
        spec = importlib.util.spec_from_file_location("map_mood_fx_loaded", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        # Sanity: it must expose the apply path we rely on.
        for fn in ("load", "resolve", "validate", "gsc_for", "gsc_usings",
                   "preset_for_map", "safe_key"):
            if not callable(getattr(mod, fn, None)):
                return None
        return mod
    except Exception:  # noqa: BLE001 - any import failure means "not usable"
        return None


def find_mood_module(search_dirs):
    """First usable map_mood.py under any of search_dirs (tools dirs)."""
    for d in search_dirs or []:
        if not d:
            continue
        for cand in (os.path.join(d, "map_mood.py"),
                     os.path.join(d, "tools", "map_mood.py")):
            mod = load_mood_module(cand)
            if mod is not None:
                return mod, cand
    return None, None


def load_data(path, mood_mod=None):
    """Load a map_moods.json. Prefers mood_mod.load() when available."""
    if mood_mod is not None:
        return mood_mod.load(path)
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------- plan model
def new_plan(map_key="imp_example", preset=""):
    return {"format": FORMAT, "map_key": map_key, "preset": preset,
            "spots": [], "lamps": [],
            "ambience": {"sound": "", "volume": 0.8}}


def load_plan(path):
    with open(path, encoding="utf-8") as fh:
        plan = json.load(fh)
    if not isinstance(plan, dict) or plan.get("format") != FORMAT:
        raise ValueError("not a %s plan file: %s" % (FORMAT, path))
    plan.setdefault("spots", [])
    plan.setdefault("lamps", [])
    plan.setdefault("ambience", {"sound": "", "volume": 0.8})
    return plan


def save_plan(plan, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(plan, fh, indent=2, sort_keys=True)
        fh.write("\n")
    return path


def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def validate_plan(plan, data=None, mood_mod=None):
    """[(level, where, text)] - level = error | warn | info.

    Refuses: unknown preset fields, unresolvable preset / map key,
    malformed spots / lamps / ambience. Spots, lamps and ambience are
    always reported as unproven (info) when present.
    """
    out = []
    if not isinstance(plan, dict):
        return [("error", "plan", "plan is not a JSON object")]
    if plan.get("format") != FORMAT:
        out.append(("error", "plan", "format must be %s" % FORMAT))
    key = str(plan.get("map_key") or "")
    if not key:
        out.append(("error", "plan", "map_key is empty"))
    elif mood_mod is not None and mood_mod.safe_key(key) != key:
        out.append(("error", "map_key " + key,
                    "not GSC-safe (map_import skips keys map_mood would rename)"))
    preset_name = str(plan.get("preset") or "")
    preset = None
    if not preset_name:
        out.append(("error", "plan", "no preset chosen"))
    elif mood_mod is not None and data is not None:
        try:
            _n, preset = mood_mod.resolve(preset_name, data)
        except Exception as e:  # noqa: BLE001 - KeyError from resolve()
            out.append(("error", "preset " + preset_name, "cannot resolve: %s" % e))
        if preset is not None:
            for k in preset:
                if k in PRESET_ALLOWED_KEYS or k.endswith(PRESET_STATUS_SUFFIX):
                    continue
                out.append(("error", "preset " + preset_name,
                            "field %r is not proven: map_mood.py emits only %s "
                            "(plus title / wish / *_status meta)" % (k, ", ".join(EMITTED_KEYS))))
            for k in (preset.get("wish") or {}):
                out.append(("info", "preset " + preset_name,
                            "wish %r is not emitted by map_mood.py" % k))
            if not any(k in preset for k in EMITTED_KEYS):
                out.append(("warn", "preset " + preset_name,
                            "no emitted setting (bank / vision / sun / sundir / pfx): "
                            "the GSC block does nothing"))
    # --- spots (plan-only)
    spots = plan.get("spots", [])
    if not isinstance(spots, list):
        out.append(("error", "spots", "spots must be a list"))
        spots = []
    seen = set()
    for i, s in enumerate(spots):
        w = "spot %d" % i
        if not isinstance(s, dict):
            out.append(("error", w, "spot is not an object"))
            continue
        sid = str(s.get("id") or "")
        if not sid:
            out.append(("error", w, "spot id is empty"))
        elif sid in seen:
            out.append(("error", w, "duplicate spot id %r" % sid))
        seen.add(sid)
        if not _is_num(s.get("x")) or not _is_num(s.get("y")):
            out.append(("error", w, "x / y must be numbers (plan units)"))
        if not str(s.get("effect") or "").strip():
            out.append(("error", w, "effect is empty"))
        inten = s.get("intensity", 0.5)
        if not _is_num(inten) or not 0 <= float(inten) <= 1:
            out.append(("error", w, "intensity must be 0..1"))
    if spots:
        out.append(("info", "spots", UNPROVEN_SPOTS))
    # --- lamps (plan-only)
    lamps = plan.get("lamps", [])
    if not isinstance(lamps, list):
        out.append(("error", "lamps", "lamps must be a list"))
        lamps = []
    seen = set()
    for i, lm in enumerate(lamps):
        w = "lamp %d" % i
        if not isinstance(lm, dict):
            out.append(("error", w, "lamp is not an object"))
            continue
        lid = str(lm.get("id") or "")
        if not lid:
            out.append(("error", w, "lamp id is empty"))
        elif lid in seen:
            out.append(("error", w, "duplicate lamp id %r" % lid))
        seen.add(lid)
        if not _is_num(lm.get("x")) or not _is_num(lm.get("y")):
            out.append(("error", w, "x / y must be numbers (plan units)"))
        c = lm.get("color")
        if (not isinstance(c, list) or len(c) != 3
                or not all(_is_num(v) and 0 <= float(v) <= 1 for v in c)):
            out.append(("error", w, "color must be [r, g, b] with each 0..1"))
        if not _is_num(lm.get("radius")) or float(lm.get("radius") or 0) <= 0:
            out.append(("error", w, "radius must be > 0"))
    if lamps:
        out.append(("info", "lamps", UNPROVEN_LAMPS))
    # --- ambience (plan-only)
    amb = plan.get("ambience", {})
    if not isinstance(amb, dict):
        out.append(("error", "ambience", "ambience must be an object"))
    else:
        snd = str(amb.get("sound") or "").strip()
        vol = amb.get("volume", 0.8)
        if snd and (not _is_num(vol) or not 0 <= float(vol) <= 1):
            out.append(("error", "ambience", "volume must be 0..1"))
        if snd:
            out.append(("info", "ambience", UNPROVEN_AMBIENCE))
    return out


def validate_data(data, mood_mod):
    """map_mood.validate() rows, or a refusal when no module is loaded."""
    if mood_mod is None:
        return [("error", "map_mood.py", "not loaded: cannot validate presets")]
    return list(mood_mod.validate(data))


# --------------------------------------------------------------------- preview
def _sun_hex(preset):
    sun = (preset or {}).get("sun")
    if isinstance(sun, list) and len(sun) == 4:
        try:
            r, g, b = (max(0.0, min(1.0, float(v))) for v in sun[:3])
            return "#%02x%02x%02x" % (round(r * 255), round(g * 255), round(b * 255))
        except (TypeError, ValueError):
            return None
    return None


def diagram_items(plan):
    """Canvas-ready items + bounds. Coordinates are plan units; the diagram
    is a sketch, never a game position."""
    pts = [(s.get("x"), s.get("y")) for s in plan.get("spots", [])
           if _is_num(s.get("x")) and _is_num(s.get("y"))]
    pts += [(lm.get("x"), lm.get("y")) for lm in plan.get("lamps", [])
            if _is_num(lm.get("x")) and _is_num(lm.get("y"))]
    if pts:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        lo_x, hi_x = min(xs), max(xs)
        lo_y, hi_y = min(ys), max(ys)
        pad = max(10.0, 0.2 * max(hi_x - lo_x, hi_y - lo_y, 1.0))
    else:
        lo_x, hi_x, lo_y, hi_y, pad = 0.0, 100.0, 0.0, 100.0, 10.0
    return {
        "bounds": {"x_min": lo_x - pad, "x_max": hi_x + pad,
                   "y_min": lo_y - pad, "y_max": hi_y + pad},
        "spots": [{"id": str(s.get("id", "")),
                   "x": s.get("x"), "y": s.get("y"),
                   "effect": str(s.get("effect", "")),
                   "intensity": s.get("intensity", 0.5)}
                  for s in plan.get("spots", [])],
        "lamps": [{"id": str(lm.get("id", "")),
                   "x": lm.get("x"), "y": lm.get("y"),
                   "color": lm.get("color"), "radius": lm.get("radius")}
                  for lm in plan.get("lamps", [])],
    }


def build_preview(plan, data=None, mood_mod=None):
    """The preview: text summary + diagram data + (mood-only) GSC.

    Never launches the game. GSC comes only from map_mood.gsc_for(); when
    map_mood is not loaded, or the preset cannot resolve, gsc is None and
    the preview says so. Spots / lamps / ambience never appear in gsc.
    """
    rows = validate_plan(plan, data, mood_mod)
    errors = [r for r in rows if r[0] == "error"]
    preset_name = str(plan.get("preset") or "")
    preset = None
    gsc = None
    gsc_note = ""
    usings = []
    if mood_mod is None:
        gsc_note = ("map_mood.py is not loaded: no GSC preview. Point the "
                    "maker at your tools dir (tools_src/tools/map_mood.py).")
    elif data is None:
        gsc_note = "no mood data loaded: no GSC preview."
    elif errors:
        gsc_note = "plan has errors: GSC preview refused until they are fixed."
    else:
        try:
            _n, preset = mood_mod.resolve(preset_name, data)
            gsc = mood_mod.gsc_for(preset_name, plan.get("map_key", ""), data)
            usings = list(mood_mod.gsc_usings(preset_name, data))
            gsc_note = ("GSC from map_mood.gsc_for() (repo apply path). "
                        "Wiring into a pack is map_import.mood_zs_gsc()'s job.")
        except Exception as e:  # noqa: BLE001
            gsc_note = "GSC preview refused: %s" % e
    if preset is None and mood_mod is not None and data is not None and preset_name:
        try:
            _n, preset = mood_mod.resolve(preset_name, data)
        except Exception:  # noqa: BLE001
            preset = None

    text = []
    text.append("FX & LIGHTING PREVIEW  --  map %s" % plan.get("map_key", "?"))
    text.append("Preset: %s%s" % (preset_name or "(none)",
                                  ("  --  " + str((preset or {}).get("title", "")))
                                  if preset and preset.get("title") else ""))
    if preset is not None:
        for k in EMITTED_KEYS:
            if k in preset:
                text.append("  %s: %s" % (k, preset[k]))
        for k in (preset.get("wish") or {}):
            text.append("  wish %s: NOT EMITTED (map_mood.py ignores wish keys)" % k)
        text.append("  usings: %s" % (", ".join(usings) if usings else "-"))
    text.append("Spots: %d   Lamps: %d   Ambience: %s" % (
        len(plan.get("spots", [])),
        len(plan.get("lamps", [])),
        (plan.get("ambience") or {}).get("sound") or "-"))
    for s in plan.get("spots", []):
        text.append("  spot %s: %s @ (%s, %s), intensity %s  [plan only]"
                    % (s.get("id"), s.get("effect"), s.get("x"), s.get("y"),
                       s.get("intensity")))
    for lm in plan.get("lamps", []):
        text.append("  lamp %s: color %s, radius %s @ (%s, %s)  [plan only]"
                    % (lm.get("id"), lm.get("color"), lm.get("radius"),
                       lm.get("x"), lm.get("y")))
    text.append("Sun swatch: %s" % (_sun_hex(preset) or "-"))
    text.append("")
    text.append("VALIDATION (%d error(s)):" % len(errors))
    for lv, w, t in rows:
        text.append("  [%s] %s: %s" % (lv.upper(), w, t))
    if not rows:
        text.append("  (no findings)")
    text.append("")
    text.append("GSC: " + gsc_note)
    unproven = []
    if plan.get("spots"):
        unproven.append("spots: " + UNPROVEN_SPOTS)
    if plan.get("lamps"):
        unproven.append("lamps: " + UNPROVEN_LAMPS)
    if (plan.get("ambience") or {}).get("sound"):
        unproven.append("ambience: " + UNPROVEN_AMBIENCE)
    return {
        "map_key": plan.get("map_key", ""),
        "preset_name": preset_name,
        "preset": preset,
        "validation": rows,
        "errors": len(errors),
        "gsc": gsc,
        "gsc_note": gsc_note,
        "usings": usings,
        "text": "\n".join(text) + "\n",
        "diagram": diagram_items(plan),
        "sun_hex": _sun_hex(preset),
        "unproven": unproven,
        "counts": {"spots": len(plan.get("spots", [])),
                   "lamps": len(plan.get("lamps", [])),
                   "ambience": 1 if (plan.get("ambience") or {}).get("sound") else 0},
    }
