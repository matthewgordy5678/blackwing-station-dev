# bw_map_content — one front door for the map-content tools (v3)

**v2 (2026-12-08, batch 2): re-routed against the PC's CURRENT tools.**
v1 routed to Muse's Dec-1 map_hide / map_remove_all / map_clear_replace;
those copies went stale and the PC's versions moved on (the remover
gained the 12-01 protections; hide/remove unified into
map_remove_hide.py). v2 routes to what actually runs now:

| command | routes to | what it does |
| --- | --- | --- |
| `hide ...` | map_remove_hide.py | the project's hide layer: preview / list / gsc / export |
| `clear ...` | map_clear_replace.py | clear-and-replace WITH the live protections: inventory / dump / parse-dump / plan / validate / gsc / apply-to-project |
| `remove-all` | clear plan --erase-all | behind the wrapper's --yes-delete guard |
| `safety` | built in | CANDIDATE vs PROTECTED audit of a host dump — using map_clear_replace.protected_reason ITSELF when the dump carries the remover's fields, so the audit can never drift from the enforcement |
| `tools` | built in | which siblings were found |

The siblings are never reimplemented; this file sits beside them in
tools_src/tools. Extra args pass through after `--`.

**Guards kept from v1:** erase-all plans and `clear gsc` refuse
without --yes-delete at the wrapper. The owner's clean-host exception
(2026-12-08 — host doors/perks/box/wall-buys/spawners removable,
list-first, per map) is bw_clean_host's flow; this guard remains the
deliberate speed bump for every other erase-all.

**v3 fix (Claude 9, check 2):** v2's safety fallback was looser than
the live protected_reason — a script_model with a script_noteworthy,
or with an empty model, came out CANDIDATE in the fallback but is
PROTECTED live. In v3 the live function, when available, judges EVERY
entity (it is total: a missing "erasable" is itself a protection), and
the fallback carries the same noteworthy and empty-model checks.
Correction that follows: on the synthetic fixture the honest
candidate count is **5, not 6** — the fountain centre has no model,
and the in-game clear only deletes an exact model match. The "6
candidates" figure in v1/v2 was itself an instance of the looseness.

**Tests:** 8/8, run against the REAL current sibling files (batch 2
copies), including live-rule parity (an erasable door is PROTECTED by
the remover's own function through this wrapper; an entity with no
erasable field at all is PROTECTED by it too) and the fallback's new
noteworthy / empty-model protections.

**Standing:** offline-tested against the current sources; staged for
Claude 9's check and Claude's merge, like every batch-2 upgrade.
