# prepare_hina_input.py — spec derived from call sites ONLY

**Status: the file is MISSING from the entire dev repo.**
Evidence: full repo file-tree listing (2,512 files, 2026-12-01, via the GitHub
API) contains zero matches for `prepare_hina`. The nearest existing file,
`tools_src/tools/prepare_handoff.py`, is a different tool (barrel loader
handoff) and contains no `.ff`/`.xpak` inventory logic.

**Nothing in this document is the file's real contents.** Everything below
comes only from the single call site and the converter docs. Do not treat
this spec as the file, and do not write a file and claim it is a recovered
original.

## Where it should live

`tools_src/tools/prepare_hina_input.py` — next to
`bo3_to_bo7_offline_converter.pyw`, which does `import prepare_hina_input`
after `sys.path.insert(0, HERE)` (HERE = the `tools/` folder).

## Call site

`tools_src/tools/bo3_to_bo7_offline_converter.pyw`, lines 132–140:

```python
import prepare_hina_input  # noqa: PLC0415 - share Map Maker's exact inventory logic
candidate = prepare_hina_input.build(
    usermap_path, candidate_path, project_key=project.get("map"), host=project.get("bo7map"))
```

## Expected interface (from that call site)

`prepare_hina_input.build(usermap_path, candidate_path, project_key=None, host=None)`

| Argument | Meaning (from the call site + caller validation) |
|---|---|
| `usermap_path` | Path to the BO3 usermap folder. The caller already validated it: it is a directory, and `zone/` (if present) else the folder itself contains at least one `.ff` AND at least one `.xpak`. |
| `candidate_path` | Path of the JSON file to write. Caller: `<temp>/bo3_fastfile_candidate.json`, later zipped as `zonetool/bo3_fastfile_candidate.json`. |
| `project_key` | `project.get("map")` — the Map Maker project key (e.g. `harvest`). |
| `host` | `project.get("bo7map")` — the BO7 host map reference. |

Returns a dict. The only return key known from the call site is
`same_stem_pair_candidates`: the caller reads
`candidate.get("same_stem_pair_candidates", [])` and counts its length as
`candidate_pair_count` in `zonetool/route_readiness.json`.

## Behaviour known from the call site and docs

- Indexes the original BO3 `.ff`/`.xpak` archives by name and SHA-256. The
  multi-GB archives stay in place and are **never copied** into the handoff
  ZIP (`docs/offline_world_converter.md`; converter route report:
  `source_archives_copied: False`).
- Same-stem `.ff`/`.xpak` names are **candidates only, not verified
  pairings** (`pairing_verified_by_zone_tool: False`).
- The call-site comment says it should "share Map Maker's exact inventory
  logic" — i.e. reuse the same inventory rules Map Maker uses, not a second
  implementation. **Which Map Maker function that is, is NOT named at the
  call site** and is unknown from the repo.
- Runs only when the user selected a BO3 usermap folder. Without one the
  converter logs "No BO3 usermap folder selected; ZoneTool fastfile
  inventory is not attached." and `candidate` stays `None`.
- The surrounding converter labels the whole route
  `source_handoff_prepared_target_contract_unavailable`: Hina's BO7 ZoneTool
  release and accepted input contract are not public, so this inventory
  cannot be verified against the real tool yet. The reported route is
  BOIII → MW2019 → BO7 Zombies
  (public posts: https://x.com/hinatyu/status/2120093109866619189).

## NOT known — do not invent

- The file's real implementation, CLI (if any), and full output schema
  beyond the one return key above.
- Whether it scans recursively or only `zone/`.
- Whether it records sizes/paths/hashes per file, and what else is in the JSON.
- Whether the file ever existed on Matthew's PC / in a private folder (it
  is absent from the public repo only).

## What to do next

1. Ask Matthew / main-pc Claude: does `prepare_hina_input.py` exist on the
   main PC (e.g. under `tools/` or a Map Maker folder)? If yes, copy it into
   `tools_src/tools/` and re-run the converter's Hina path.
2. If not, write it as a **new** file from this spec (inventory by name +
   SHA-256, same-stem `.ff`/`.xpak` candidates, write JSON, return the dict)
   — do not claim the result matches a lost original.
3. Until then the converter's Hina path fails at `import
   prepare_hina_input` whenever a usermap folder is selected; without a
   usermap folder it works and simply omits the inventory.
