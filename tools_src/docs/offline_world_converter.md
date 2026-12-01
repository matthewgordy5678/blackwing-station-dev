# BO3 → BO7 Offline Converter

The converter combines the existing Map Maker export steps into one private offline ZIP:

1. Exports per-room BO3 geometry in the saved project's BO7 host coordinates, with linked source textures.
2. Builds the existing `bw_model` intermediates with LODs, material metadata, collision box estimates and Cast sidecars. DDS output is omitted because BO7's exact texture compression settings are not verified.
3. Runs the model bundle checker, writes a file-hash manifest, creates the ZIP and rechecks its entries.
4. Adds a Hina ZoneTool route-readiness report. Optionally, inventory the original BO3 usermap's `.ff` and `.xpak` files by path, size and SHA-256. The large source archives stay in their original folder and are not copied into the ZIP.

The reported route is **BOIII → MW2019 → BO7 Zombies**. The package groups our checked source art with candidate BO3 FastFile fingerprints so the inputs can be reviewed together when Hina's tool is released. Same-stem `.ff`/`.xpak` names are only candidates; exact pairing, accepted input versions, MW2019 install requirements, and the intermediate format are not confirmed.

The result is a conversion handoff for future supported tools. It is **not** an MW2019 FastFile, native BO7 model, zone, XSUB, or loadable mod. It does not register assets in Kronos, compile navigation, or write into a game folder. Hina's BO7 ZoneTool remains an unreleased proof of concept with no public input contract.

Use **BO3 → BO7 Offline Converter** from Blackwing Studio's Maps list. Select a saved Map Maker project, optionally select the BO3 usermap folder containing `zone\*.ff` and `zone\*.xpak`, and choose a new output ZIP. The optional archive scan hashes the files but never copies them. Existing outputs are never overwritten. Keep generated source-art bundles and local path/hash manifests private.

The ZIP includes `zonetool/route_readiness.json`, a readable note, and—if selected—`zonetool/bo3_fastfile_candidate.json`. It deliberately labels the route as **handoff prepared / target contract unavailable**; it does not claim the current `.bw_model`/Cast files are accepted MW2019 input.

Command line:

```powershell
py -3 tools\bo3_to_bo7_offline_converter.pyw data\maps\imp_harvest_lf.json --out D:\zm_bo7_map_export\harvest\Harvest_Hina_handoff.zip --bo3-usermap "E:\SteamLibrary\steamapps\common\Call of Duty Black Ops III 455130\usermaps\zm_harvest_feast"
```

The hash scan can take time for multi-gigabyte XPaks. Do not share the resulting manifest publicly: it contains local paths and fingerprints of proprietary game data.
