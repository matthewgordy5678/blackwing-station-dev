"""ee_item_chain.py -- audit the item / needs chain of a Blackwing Easter egg.

The headline fact this module exists for: the EE runner NEVER enforces
`needs`, and never reads the collected items.

  * mods/blackwing_menu/gsc_src/zm_blackwing_ee_runner.gsc:135 sets
    `level.bwe_items = ""`, :483-485 appends each completed step's `item`
    to it, and nothing in the 1186-line file ever reads `level.bwe_items`.
  * The word `needs` never appears in the runner at all.
  * ee_core.rows_of() (ee_core.py:437) has no slot for `needs` -- the row
    format carries `item` but drops `needs`, so the runner never sees it.
  * The Maker UI (ee_maker.pyw:206) says "Needs item -- optional: checked
    against earlier steps", but in game it gates nothing: a step with an
    ungiven `needs` still completes.

So the whole item chain is flavour text unless the designer orders the
steps so the giver must complete first -- the runner only plays steps in
order. Nothing in this module invents a runner change; that is an owner
decision (see README.md).

What the audit checks, in PLAY order (not list order -- the runner plays
steps by following each step's `next`: "" = the next step in the list,
"end" = finish, otherwise jump to the named id; see runner bwe_next_index
:413-431 and ee_core.problems() reachability walk):

  * duplicate item names (two steps giving the same item);
  * needs with no giver at all;
  * needs whose giver plays AFTER the needer (or is the needer itself,
    or is never reached from step 1);
  * items given that no step ever needs;
  * `collect` steps that give no item (often a delivery / reach-the-spot
    step rather than a pickup -- firefly q18 is documented as such);
  * a single warn, once per EE, whenever any step sets `needs`, stating
    plainly that the runner does not enforce it.

Every finding is a `warn`, never an `error`, by design: because the runner
ignores the chain, a broken chain cannot break the EE -- it can only
mislead the designer or the player. Findings are (level, text) pairs in
the same shape as ee_core.problems().

Two input shapes are supported:

  * EE Maker dicts (data/ee/<map>.json): steps play in `next`-chain order
    from step 1 -- see play_order_maker().
  * map_ee_steps lists (tools/map_ee_steps.py): steps play in topological
    order of their `requires` DAG -- see play_order_requires(), which
    mirrors map_ee_steps.order(). An explicit `needs` is audited as
    written; where a step has no explicit `needs`, map_ee_steps export
    (to_ee_maker) derives one from the nearest required step that gives
    an item, so audit_map_steps() audits the EFFECTIVE needs (explicit,
    else derived) and notes each derivation as an `info` finding.

Stdlib only. Offline only. This module never starts or touches BO7, and
nothing here makes BO7 load new BO3 models.
"""

import json
import sys

__version__ = "1.0"

NOT_ENFORCED = (
    "needs is not enforced by the runner: "
    "zm_blackwing_ee_runner.gsc never reads level.bwe_items "
    "(set at :135, appended at :483-485) and the word 'needs' never "
    "appears in it; ee_core.rows_of() drops the field, so the runner "
    "never sees it -- a step with needs still completes in game "
    "without the item"
)

_GUARD = 1000


def _text(s, field):
    """A step field as stripped text ("" when missing / not a string)."""
    v = s.get(field) if isinstance(s, dict) else None
    return str(v).strip() if v is not None else ""


def _tag(steps, i):
    """The problems()-style tag for list position i: 'step N (id)'."""
    sid = steps[i].get("id") if isinstance(steps[i], dict) else None
    return "step %d (%s)" % (i + 1, sid)


# ================================================================= play order

def play_order_maker(steps):
    """Play order of an EE Maker step list, following the `next` chain.

    Mirrors the runner (bwe_next_index, runner.gsc:413-431) and the
    reachability walk in ee_core.problems(): start at step 1; "" (or "-")
    means the next step in the list, "end" ends the EE, otherwise jump to
    the named id, falling back to the next step in the list when the id
    does not exist. -> (order, unreachable, looped) where order /
    unreachable are lists of list-indices and looped is True when the
    chain revisits a step (the EE would never end).
    """
    ids = [s.get("id") if isinstance(s, dict) else None for s in steps]
    order, i, guard, looped = [], 0, 0, False
    while 0 <= i < len(steps) and guard < _GUARD:
        guard += 1
        if i in order:
            looped = True
            break
        order.append(i)
        nx = _text(steps[i], "next")
        if nx == "end":
            break
        i = ids.index(nx) if nx in ids else i + 1
    unreachable = [k for k in range(len(steps)) if k not in order]
    return order, unreachable, looped


def play_order_requires(steps):
    """Topological play order of a map_ee_steps list (its `requires` DAG).

    Mirrors map_ee_steps.order(): Kahn, ties keep list order.
    -> (order, cycle) where order is a list of list-indices in play order
    and cycle is the list of step ids left over when the DAG has a loop
    (empty when there is none).
    """
    ids = [s.get("id") if isinstance(s, dict) else None for s in steps]
    idx_of = {sid: k for k, sid in enumerate(ids)}
    deps = {}
    for k, s in enumerate(steps):
        req = s.get("requires") if isinstance(s, dict) else None
        deps[k] = [idx_of[r] for r in (req or []) if r in idx_of]
    done, order = set(), []
    while len(order) < len(ids):
        nxt = next((k for k in range(len(ids))
                    if k not in done and all(d in done for d in deps[k])), None)
        if nxt is None:
            return order, [ids[k] for k in range(len(ids)) if k not in done]
        done.add(nxt)
        order.append(nxt)
    return order, []


# ==================================================================== audit

def audit_steps(steps, play_order):
    """Audit one step list against a play order (list of list-indices).

    -> [(level, text)] in the ee_core.problems() shape. `play_order` is
    the order the steps actually play in (next-chain order for EE Maker
    dicts, topological order for map_ee_steps lists). Steps absent from
    play_order are never reached, so their items do not count as given
    in play and their needs are not evaluated (unreachability itself is
    ee_core.problems() / map_ee_steps.validate() territory, not this
    audit's -- except where a needer waits on an unreachable giver,
    which is named in the finding).
    """
    out = []
    add = lambda lv, t: out.append((lv, t))  # noqa: E731
    if not steps:
        return out
    pos = {k: p for p, k in enumerate(play_order)}
    played = [k for k in play_order if 0 <= k < len(steps)]

    # --- the headline warn, once per EE --------------------------------
    if any(_text(steps[k], "needs") for k in played):
        add("warn", NOT_ENFORCED)

    # --- duplicate item names ------------------------------------------
    givers_all = {}
    for k, s in enumerate(steps):
        item = _text(s, "item")
        if item:
            givers_all.setdefault(item, []).append(k)
    for item, ks in givers_all.items():
        if len(ks) > 1:
            add("warn", "item '%s' is given by more than one step: %s"
                % (item, ", ".join(_tag(steps, k) for k in ks)))

    # --- needs, checked in play order ----------------------------------
    # First giver of each item IN PLAY ORDER (earliest giver decides:
    # if the earliest giver plays before the needer, the need is met).
    first_giver = {}
    for p, k in enumerate(played):
        item = _text(steps[k], "item")
        if item and item not in first_giver:
            first_giver[item] = k
    for k in played:
        need = _text(steps[k], "needs")
        if not need:
            continue
        tag = _tag(steps, k)
        if need == _text(steps[k], "item"):
            add("warn", "%s: needs item '%s' that this step itself gives"
                % (tag, need))
        elif need not in first_giver:
            if need in givers_all:
                gk = givers_all[need][0]
                add("warn", "%s: needs item '%s' that no step played before "
                    "it gives (%s gives it but is never reached from step 1)"
                    % (tag, need, _tag(steps, gk)))
            else:
                add("warn", "%s: needs item '%s' that no step gives"
                    % (tag, need))
        elif pos[first_giver[need]] > pos[k]:
            gk = first_giver[need]
            add("warn", "%s: needs item '%s' that %s gives, but that step "
                "plays after this one (play position %d, this step is at "
                "play position %d)"
                % (tag, need, _tag(steps, gk), pos[gk] + 1, pos[k] + 1))

    # --- items given that no step ever needs ---------------------------
    needed = {_text(steps[k], "needs") for k in played}
    needed.discard("")
    for item, ks in givers_all.items():
        if item not in needed:
            add("warn", "item '%s' given by %s is never needed by any step"
                % (item, _tag(steps, ks[0])))

    # --- collect steps that give no item --------------------------------
    for k in played:
        if _text(steps[k], "trigger") == "collect" and not _text(steps[k], "item"):
            add("warn", "%s: 'collect' step gives no item (fine if this step "
                "is a delivery / reach-the-spot step rather than a pickup)"
                % _tag(steps, k))
    return out


def audit(ee_dict):
    """Audit an EE Maker dict (data/ee/<map>.json) -> [(level, text)].

    Play order is the `next`-chain order from step 1. Raises ValueError
    on bad input (not a dict, or steps missing / not a list). Unreachable
    steps and loops are NOT reported here -- ee_core.problems() owns
    those; this audit only judges the item chain over the steps that
    actually play.
    """
    if not isinstance(ee_dict, dict):
        raise ValueError("Easter egg data must be an object (map / steps / boss)")
    steps = ee_dict.get("steps")
    if not isinstance(steps, list):
        raise ValueError("steps must be a list of steps")
    order, _unreachable, _looped = play_order_maker(steps)
    return audit_steps(steps, order)


def _derived_needs(steps):
    """Effective needs for a map_ee_steps list, as export derives them.

    Mirrors map_ee_steps.to_ee_maker(): a step with no explicit `needs`
    takes the item of the nearest required step that gives one (the last
    entry of its `requires` list that gives an item, scanning backwards).
    -> (effective_steps, derived) where effective_steps are copies with
    `needs` filled in, and derived is {list-index: (item, giver-id)}.
    """
    by_id = {s.get("id"): s for s in steps if isinstance(s, dict)}
    eff, derived = [], {}
    for k, s in enumerate(steps):
        s = dict(s) if isinstance(s, dict) else {}
        if not _text(s, "needs"):
            for r in reversed(s.get("requires") or []):
                giver = by_id.get(r)
                if giver is not None and _text(giver, "item"):
                    s["needs"] = _text(giver, "item")
                    derived[k] = (_text(giver, "item"), r)
                    break
        eff.append(s)
    return eff, derived


def audit_map_steps(steps):
    """Audit a map_ee_steps list (steps with a `requires` DAG).

    -> [(level, text)]. Play order is topological (map_ee_steps.order());
    on a loop the cyclic steps are audited in list order after the
    ordered prefix, exactly as to_ee_maker exports them, and the loop is
    reported once as a warn. Steps are audited with their EFFECTIVE
    needs (explicit, else the one export would derive from `requires`);
    each derivation is reported as an `info` finding so the designer can
    see what the export will add. Raises ValueError on bad input.
    """
    if not isinstance(steps, list):
        raise ValueError("steps must be a list of steps")
    order, cycle = play_order_requires(steps)
    out = []
    if cycle:
        out.append(("warn", "requires form a loop (or wait on a loop): %s"
                    % ", ".join(cycle)))
    eff, derived = _derived_needs(steps)
    for k in sorted(derived):
        item, giver = derived[k]
        out.append(("info", "%s: export will set needs='%s' (nearest "
                    "required step that gives one: %s)"
                    % (_tag(steps, k), item, giver)))
    if cycle:
        cyc_ids = set(cycle)
        full_order = order + [i for i, s in enumerate(steps)
                              if isinstance(s, dict) and s.get("id") in cyc_ids]
    else:
        full_order = order
    return out + audit_steps(eff, full_order)


# ====================================================================== CLI

def _load_file(path):
    """-> (kind, steps_or_ee) with kind 'maker' or 'map_steps'.

    Raises ValueError with a plain message on bad input (unreadable file,
    bad JSON, wrong shape). A top-level list is a map_ee_steps list; a
    dict with steps is a map_ee_steps list when any step carries
    `requires`, else an EE Maker dict.
    """
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as e:
        raise ValueError("cannot read %s: %s" % (path, e))
    except ValueError as e:
        raise ValueError("%s is not valid JSON: %s" % (path, e))
    if isinstance(data, list):
        return "map_steps", data
    if not isinstance(data, dict):
        raise ValueError("%s: expected an Easter egg object or a step list" % path)
    steps = data.get("steps")
    if not isinstance(steps, list):
        raise ValueError("%s: 'steps' must be a list of steps" % path)
    if any(isinstance(s, dict) and "requires" in s for s in steps):
        return "map_steps", steps
    return "maker", data


def _audit_loaded(kind, data):
    if kind == "maker":
        findings = audit(data)
        order, _u, _l = play_order_maker(data.get("steps") or [])
        play_ids = [str(data["steps"][k].get("id"))
                    if isinstance(data["steps"][k], dict) else "?"
                    for k in order]
    else:
        findings = audit_map_steps(data)
        order, _c = play_order_requires(data)
        play_ids = [str(data[k].get("id"))
                    if isinstance(data[k], dict) else "?"
                    for k in order]
    return findings, play_ids


def main(argv=None):
    """CLI: check <ee.json ...> [--json]. Exit 0 clean, 1 problems found,
    2 bad input. Only error/warn findings count as problems; `info`
    findings (export derivations) do not."""
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    if not argv or argv[0] != "check" or len(argv) < 2:
        print("usage: ee_item_chain.py check <ee.json ...> [--json]",
              file=sys.stderr)
        return 2
    results, bad, problems = [], False, 0
    for path in argv[1:]:
        try:
            kind, data = _load_file(path)
            findings, play_ids = _audit_loaded(kind, data)
        except ValueError as e:
            results.append({"file": path, "error": str(e)})
            bad = True
            continue
        results.append({"file": path, "kind": kind,
                        "play_order": play_ids,
                        "problems": [[lv, t] for lv, t in findings]})
        problems += sum(1 for lv, _t in findings if lv in ("error", "warn"))
    if as_json:
        print(json.dumps({"results": results,
                          "problems_found": problems}, indent=1))
    else:
        for r in results:
            if "error" in r:
                print("== %s: BAD INPUT: %s" % (r["file"], r["error"]),
                      file=sys.stderr)
                continue
            print("== %s (%s) ==" % (r["file"], r["kind"]))
            print("   play order: %s" % " > ".join(r["play_order"]))
            if r["problems"]:
                for lv, t in r["problems"]:
                    print("   %s: %s" % (lv.upper(), t))
            else:
                print("   clean: no item-chain problems")
    return 2 if bad else (1 if problems else 0)


if __name__ == "__main__":
    sys.exit(main())
