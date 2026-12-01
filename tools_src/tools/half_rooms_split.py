"""tools/half_rooms_split.py SRC_PROJECT OUT_KEY [--no-compile]   (main pc helper GIANT-KOWA+BLACKWING, 11-30)
Copy a built import project to a new key, split every streamed room down to HALF the free budget (the arena-build
rule, applied to a Standard build) using map_import's own fit_rooms, save it, and build the pack into staging.
No tool file is edited: unit_cap is replaced in memory only. The saved project keeps the split rooms, so a later
`map_import.py bundle` (whose fit_rooms only splits above the full budget) uses them unchanged."""
import sys, os, json, copy
sys.path.insert(0, r"C:\BO7 Kronos\blackwing_bo7_prototype\tools")
import map_maker_core as M
import map_import as MI

src, key = sys.argv[1], sys.argv[2]
no_compile = "--no-compile" in sys.argv
MI.unit_cap = lambda proj: MI.room_free(proj) // 2
proj = copy.deepcopy(M.load_project(src))
proj["map"] = MI.key_of(key)
plan = MI.fit_rooms(proj)
half = MI.room_free(proj) // 2
over = [(r["room"], len(r["tiles"])) for r in plan["rooms"] if len(r["tiles"]) > half]
proj.setdefault("log", []).append("%s half-budget room split (half of %d free = %d) from %s" % (
    M.now(), MI.room_free(proj), half, os.path.basename(src)))
print("saved", M.save_project(proj, os.path.join(M.MAPS_DIR, proj["map"] + ".json")))
print("rooms %d, still over half (%d): %s" % (len(plan["rooms"]), half, over))
sys.exit(0 if MI.build_pack(proj, no_compile) else 1)
