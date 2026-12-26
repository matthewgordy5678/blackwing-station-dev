# bw_clean_host — clean a BO7 host map for a Blackwing build

**The ask:** a remove-all for BO7 host maps, so a build starts from a
clean map. This is the clean-host front end over the same dump data
and matching constructs as map_clear_replace / map_remove_all.

**What it removes** (the host's script-placed layer, deleted by GSC at
match start): the host's doors, perk machines, wall-buys, mystery box,
zombie spawners/risers, triggers and props — everything Ashes (or any
host) placed by script, grouped by category in the list.

**Owner decision (Matthew, 2026-12-08):** clean-host removal of the
HOST's doors, perks, box, wall-buys and spawners is **allowed** —
list first, per map, owner OK on each list. This is a named exception
to the 12-01 protections, scoped to cleaning a host whose own gameplay
the build replaces (Kino brings its own doors/perks/box/spawns). The
12-01 protections themselves stay in force everywhere else, including
bw_map_content's safety mode.

**What it cannot remove:** ground, rocks, buildings, sky. Those are
brush/worldspawn baked into the host's map file; no script can delete
them. The list says so per entity, so an approved list is honest about
what stays. Pair with the lift/cover approach (Kino sits 4,300 units
above Ashes' rocks for this reason) and Claude 3's sky work.

**Kept on purpose:** player starts (the engine needs one for the first
spawn; the pack moves players to its own anchor right after), our own
pack props (`bw_` / `kmod_` / `blackwing` — never our pieces), brush,
and anything with no classname. `--remove-player-starts` exists and is
labelled DANGEROUS in its own output.

**Workflow (approval-first, per map):**

```
py -3.12 bw_clean_host.py list --entities host_entities.json --out removal_list.md
py -3.12 bw_clean_host.py gsc  --entities host_entities.json --out bw_clean_host.gsc --key imp_kino
```

`list` produces the removal list Matthew approves for that map.
`gsc` emits the delete block (named entities by targetname; unnamed
script_models by model + origin, the proven getentarray / distance2d /
model-guard constructs; team GSC rules: level. state, no literal 0).
Emitting installs nothing — Claude merges after approval, Matthew
runs the in-game check.

**Checked:** tests 5/5 on the shipped example dump (synthetic data,
real shape): 11 removed across doors / perk machines / wall-buys /
mystery box / zombie spawns / props; player start, brush, the
no-classname entity and the model-less fountain centre kept, each
with its reason. (The fountain centre was removed in the first build;
it has no model and no name, so it cannot be matched exactly in game
— kept since the hardening that followed Claude 9's bw_map_content
check-2 finding, the same principle the live remover enforces.) The bundled
`sample_removal_list.md` and `sample_clean_host.gsc` are that run's
output.

**Standing:** same as the rest of the family — test-proven offline,
staged until Claude 9's check and the owner's per-map OK; nothing has
been removed in-game yet.
