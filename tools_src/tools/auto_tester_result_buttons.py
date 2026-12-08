# owner: Claude 10 (RESULT-BUTTONS-122, 2026-12-07); used by auto_tester_probe_panel.py (Claude 4's), hook only
"""Auto Tester "Probe session" panel: two read-only result buttons next to "Pre-live gate".

  Probe result   tools/bw_probe_result.py --json   the Ashes probe run (A-PASS / A-FAIL / ...), newest Auto Tester probe run
  Run B result   tools/bw_runb_result.py --json    the Kino floor run (B-PASS / B-FAIL / B-NOT-LOADED / B-INCOMPLETE),
                                                   newest session folder bw_probe_session watch saved

Both readers only read logs and result files: they change nothing, so the buttons may run while BO7 runs (the Run B reader
itself answers B-INCOMPLETE "BO7 is still running" for live files). Rows go into the panel's existing tree as PASS (green),
FAIL (red) or INCOMPLETE (amber). Output that cannot be read is a FAIL row, never a pass. No free-form arguments.
Bundled together in the exe (tools/registry/auto_tester.json helpers): this module, bw_runb_result.py, bw_probe_result.py
and bw_probe_smz.py (the readers import each other from their own folder).
"""
import json

import auto_tester_probe_panel as PP

KEYS = ("probe_a", "runb")
BUTTONS = (("probe_a", "Probe result", "#4a3a6a"), ("runb", "Run B result", "#4a3a6a"))
SCRIPTS = {"probe_a": "bw_probe_result.py", "runb": "bw_runb_result.py"}
TITLE = {"probe_a": "Probe result", "runb": "Run B result"}

# reader outcome -> tree tag. Anything not listed is INCOMPLETE (no verdict), never PASS.
TAG = {"A-PASS": "PASS", "A-FAIL": "FAIL", "A-OTHER": "FAIL", "A-LOAD-NOFLOOR": "FAIL",
       "B-PASS": "PASS", "B-FAIL": "FAIL", "B-NOT-LOADED": "FAIL",
       "PASS": "PASS", "FAIL": "FAIL", "NOT-LOADED": "FAIL"}
RUNB_PARTS = (("fatal", "no fatal"), ("zone", "SMZ floor zone"), ("walk", "walk 8 points"), ("falls", "h_falls holes"))


def tag_for(result):
    return TAG.get(str(result or ""), "INCOMPLETE")


def result_cmd(key):
    """argv for the reader of this button: <python> <reader> --json; nothing else."""
    if key not in SCRIPTS:
        raise ValueError("unknown result button %r" % key)
    return PP.python_cmd() + [PP.find_script(SCRIPTS[key]), "--json"]


def _runb_rows(d):
    rows = [("Run B", d["outcome"], d.get("verdict", ""), tag_for(d["outcome"]))]
    parts = d.get("parts") or {}
    for k, label in RUNB_PARTS:
        p = parts.get(k)
        if not isinstance(p, dict):
            rows.append((label, "INCOMPLETE", "not in the reader output", "INCOMPLETE"))
            continue
        rows.append((label, p.get("result", "?"), p.get("detail", ""), tag_for(p.get("result"))))
        rows += [("", "", "  " + str(ev), "") for ev in (p.get("evidence") or [])]
    if "evidence" in d:   # TESTER-EVIDENCE-244: the session folder's gameplay evidence (bw_live_evidence.check)
        ok = d["evidence"] == "LIVE-EVIDENCE-OK"
        rows.append(("gameplay evidence", "OK" if ok else "UNVERIFIED", str(d["evidence"]), "PASS" if ok else "INCOMPLETE"))
    rows += [("note", "", str(n), "") for n in (d.get("notes") or [])]
    return rows


def _probe_rows(d):
    out = d["outcome"]
    ev = [str(e) for e in (d.get("evidence") or [])]
    why = next((e for e in ev if not e.startswith(("log ", "crash.txt", "SMZ", "  before"))), "")  # the reader's own reason line
    lead = "%s%s%s" % (out, ": " + why if why else "",
                       "   (the old session itself: %s)" % d["session_outcome"] if d.get("session_outcome") else "")
    rows = [("Probe A", out, lead, tag_for(out)),
            ("session", "", "pid %s, started %s; run %s" % (d.get("session_pid"), d.get("session_start"), d.get("run")), ""),
            ("slab / control z", "", "slab %s, control %s" % (d.get("slab_z"), d.get("control_z")), "")]
    if d.get("smz_zone"):
        rows.append(("SMZ zone", d["smz_zone"], "Stock Mod Zones status of %s" % d.get("package"), ""))
    rows += [("", "", "  " + str(ev), "") for ev in (d.get("evidence") or [])]
    return rows


def parse_result(key, rc, stdout):
    """reader --json output -> (outcome, headline, rows [(check, result, detail, tag)]). Unreadable -> FAIL."""
    try:
        d = json.loads(stdout)
        if not isinstance(d, dict) or not d.get("outcome"):
            raise ValueError("no outcome")
        rows = _runb_rows(d) if key == "runb" else _probe_rows(d)
        head = d.get("verdict") if key == "runb" else rows[0][2]
        return d["outcome"], head or d["outcome"], rows
    except (TypeError, ValueError, AttributeError, KeyError) as e:
        tail = (stdout or "").strip().splitlines()[-1:] or ["no output"]
        why = "not readable (exit %s, %s): %s" % (rc, type(e).__name__, tail[0][:200])
        return "UNREADABLE", "%s: %s" % (TITLE.get(key, key), why), [(TITLE.get(key, key), "FAIL", why, "FAIL")]


def report_text(key, outcome, head, rows):
    lines = ["%s: %s" % (TITLE.get(key, key), outcome), head, ""]
    for chk, res, det, _tag in rows:
        lines.append("  %-18s %-12s %s" % (chk, res, det))
    lines += ["", "read-only: nothing was changed", ""]
    return "\n".join(lines)


# ---- panel hook (Tk side). The panel calls add_buttons() once, result_cmd() in do() and fill() in done(). ----
def add_buttons(panel, app, bar):
    """the two buttons, after "Pre-live gate" (the tree does not exist yet here; fill() sets the INCOMPLETE colour)."""
    for key, text, color in BUTTONS:
        b = app._btn(bar, text, (lambda k=key: panel.do(k)), color, font=("Segoe UI", 10, "bold"))
        b.pack(side="left", padx=4)
        panel.buttons[key] = b


def fill(panel, key, rc, text):
    """show the reader result in the panel's tree + status line; returns the text for the output box."""
    outcome, head, rows = parse_result(key, rc, text)
    panel.tree.tag_configure("INCOMPLETE", foreground=panel.c["WARN"])
    panel.tree.delete(*panel.tree.get_children())
    for chk, res, det, tag in rows:
        panel.tree.insert("", "end", values=(chk, res, det), tags=((tag,) if tag else ()))
    color = {"PASS": "GOOD", "FAIL": "BAD"}.get(tag_for(outcome) if outcome != "UNREADABLE" else "FAIL", "WARN")
    panel.say(head[:300], panel.c[color])
    return report_text(key, outcome, head, rows) + "\n---- reader output (--json) ----\n" + (text or "")
