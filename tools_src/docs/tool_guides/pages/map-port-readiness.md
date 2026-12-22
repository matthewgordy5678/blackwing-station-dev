# Map Port Readiness
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\map_port_readiness.pyw` · **Window:** Map Port Readiness · **Category:** maps
**Registry:** `tools\registry\map_port_readiness.json`
**Source:** Registry map_port_readiness.json + tools\map_port_readiness.pyw source (script_budget, entity_budget).

## What it is for
Check whether a map is ready to port: original room mesh and base-colour files, world settings the export does not cover, fit on the existing BO7 host navmesh, the real 64-script budget and the per-cell entity budget — read-only.

## When to use it
- Before you commit time to a map, to find out what is missing or will not fit.
- You want the honest script-slot and entity-budget numbers for a project.

## Step by step
1. Open Map Port Readiness.
2. Point it at the source art and the project.
3. It checks the original room mesh and base-colour files, flags world settings not covered by the export, and scores the fit on the existing BO7 host navmesh.
4. Read the script budget meter: the REAL 64-script slot count (what map_import's bundle prints). If the meter cannot run it reports SKIPPED — never a pass.
5. Read the entity budget: per-cell live entity load. A peak over the work cap, or a room that alone exceeds it next to the fixed load, is a readiness failure. Also SKIPPED, never a pass, if the meter cannot run.
6. Fix what it flags, then run it again.

## What good output looks like
Every check reports a result (not SKIPPED), the readiness score is shown with its failures and warnings listed, and the script meter shows headroom under 64.

## When it fails
- **A meter reports SKIPPED:** That is not a pass. The meter could not run on this PC — treat the check as unproven and re-run it where the meter works before you rely on it.
- **Script slots show only 2 or fewer free:** The meter warns: one more bundle part drops a script. Bundle or remove scripts before you add anything.
- **Entity budget fails on a room:** That room alone exceeds the load next to the fixed load. Split the room or move entities out of it.

## What it does NOT do
- Read-only. It does not edit the source art or the navmesh, and it does not load any assets into BO7.
- It does not approve a map by itself — a SKIPPED meter is an unanswered question, not a pass.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Map Port Readiness window
> State to capture: a project checked with the readiness score, failures/warnings lists, and both budget meters visible
> Save as: `screenshots/map-port-readiness-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry map_port_readiness.json + tools\map_port_readiness.pyw source (script_budget, entity_budget). If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
