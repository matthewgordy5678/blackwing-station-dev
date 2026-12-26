# bw_ownmap_host_check — Kino-on-native host readiness audit (blocker row 12)

**The blocker.** Row 12 / MS3: Kino's 11 model zones load live on Ashes, but
on the native map they only arrive if each mod's `zone_maps` also names
`zm_blackwing_test` — SMZ serves a zone only into the zone lists of the maps
its `zone_maps` names. Nobody had audited all the Kino mods for that. This
tool is that audit.

**What it does.** Point it at a mods folder (every subfolder with a
`mod.json`). For each mod it reports:

- `READY` — `zone_maps` names the target map
- `MISSING` — `zone_maps` exists but doesn't name it (fix: add it, re-run)
- `NO_MAPS` — no `zone_maps` at all; where the zone goes is the loader
  default, an owner decision, not a silent pass
- `OWN_MAP` — the package is the host itself (its zones are the host zones;
  never double-counted)
- `NO_JSON` — no readable `mod.json`

Then the totals: READY mod zones against the 13-zone cap — the cap counts
OUR zones only; the host's stock zones don't count (fixed 2026-12-08 after
Claude 9's check; evidence: 13 own zones on Ashes played 12 minutes
clean). Over the cap, it points at `bw_zone_step_planner`.

**Run it (PC)**

```
py -3.12 bw_ownmap_host_check.py <mods folder> [--map zm_blackwing_test]
```

**Honest limits**
- Verified here against the real v5 `mod.json` (reads as OWN_MAP, 6 zones)
  and synthetic packages for the other four states (5 tests, all passing).
  The real Kino mods are on the PC — the first full audit happens there.
- `zone_maps` is looked for at the top level of `mod.json` and inside
  `zones` / `zone_load` / `smz` blocks; if a mod keeps it somewhere else,
  it will read NO_MAPS and the mod needs a human look.
- Read-only: it audits; it does not edit any mod.json.
