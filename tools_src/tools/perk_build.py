"""Blackwing Perk Maker: CHECK and SAVE & BUILD (main pc helper PERK MAKER, 11-29). Run with py -3.12 (lupa + Pillow).

    py -3.12 perk_build.py --pending <pending.json> --stage <dir>            CHECK: build everything into <dir>, run the checks
    py -3.12 perk_build.py --pending <pending.json> --stage <dir> --apply    SAVE & BUILD: the same, then (only when every check
                                                                            passes) back up and copy the results into the game
    py -3.12 perk_build.py --stage <dir>                                    the same with no changes (rebuild + check what is there)

pending.json (written by perk_maker.pyw):
  {"perks": [...all perks...], "dirty": [idx, ...], "removed": [{"idx": n, "id": "x"}],
   "research": {"<perk_id>": entry | null}, "icon_jobs": [{"id", "idx", "name", "symbol", "rgb", "badge"}],
   "slot_icons": [{"symbol", "rgb"}]}
Only the perks in "dirty" / "removed" / "research" change; everything else is read fresh from the files at build time, so
work another agent did meanwhile is kept (the game files win for rows nobody touched here).

Steps: 1 merge  2 stage (perks Lua + GSC blocks, research JSON + Lua, icons, perk-test tables)  3 checks: lupa (Lua 5.1)
runs both Lua files and counts the perks, acts gscc -g bo7 -p pc compiles both GSC files, gscd -a must show 0 GetZero,
every perk's own checks  4 (--apply) backup to <backups>\\<MMDD_HHMM>_perkmaker\\, copy, verify.
The last line printed is "RESULT <json>".
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import perks_gen as G  # noqa: E402
import items_gen as IG  # noqa: E402

try:  # bw_paths (TOOLS EXE 11-29): acts.exe next to the exe / in Kronos / configured; backups D: or <workbench>\Backups
    import bw_paths
    ACTS = bw_paths.acts() or os.path.join(G.REAL_KRONOS, "tools", "acts.exe")
    BACKUP_ROOT = os.environ.get("BW_PERKMAKER_BACKUP") or bw_paths.backups()
except ImportError:
    ACTS = os.path.join(G.REAL_KRONOS, "tools", "acts.exe")
    BACKUP_ROOT = os.environ.get("BW_PERKMAKER_BACKUP") or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Backups")

RESULT = {"ok": False, "steps": [], "errors": [], "warnings": [], "changed": [], "backup": None, "new_perks": []}


def say(msg):
    print(msg, flush=True)


def step(name, ok, detail=""):
    RESULT["steps"].append({"step": name, "ok": bool(ok), "detail": detail})
    say("%s %s%s" % ("PASS" if ok else "FAIL", name, (" - " + detail) if detail else ""))
    if not ok:
        RESULT["errors"].append("%s: %s" % (name, detail))


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def mtime(path):
    return os.path.getmtime(path) if os.path.exists(path) else None


# ------------------------------------------------------------------ 1. merge
def merge(pending):
    data = G.load_perks(create=True)
    G.sync_from_files(data)       # files win for rows nobody changed here
    base = {p["idx"]: p for p in data["perks"]}
    base_ids = {p["id"]: p["idx"] for p in data["perks"]}
    pend = {p["idx"]: p for p in pending.get("perks", [])}
    removed = pending.get("removed") or []
    for r in removed:
        p = base.get(r["idx"])
        if p is None or p["id"] != r["id"]:
            continue
        if p.get("made_by") != "perk_maker":
            raise SystemExit("refused: only perks made with the Perk Maker can be removed (#%d %s)" % (p["idx"], p["name"]))
        del base[r["idx"]]
        base_ids.pop(r["id"], None)
    if removed:
        left = sorted(base)
        if left != list(range(len(left))):
            raise SystemExit("refused: only the LAST perk(s) can be removed (removing #%s would leave a gap)"
                             % ",".join(str(r["idx"]) for r in removed))
    new_ids = []
    for idx in sorted(pending.get("dirty") or []):
        p = json.loads(json.dumps(pend[idx]))
        if p["id"] in base_ids and base_ids[p["id"]] == idx:
            base[idx] = p                      # an edit of an existing perk
        elif p["id"] in base_ids:
            raise SystemExit("refused: id %s is already perk #%d" % (p["id"], base_ids[p["id"]]))
        else:                                  # a NEW perk: the next free number at build time
            p["idx"] = max(list(base) + [-1]) + 1
            base[p["idx"]] = p
            base_ids[p["id"]] = p["idx"]
            new_ids.append(p["id"])
    data["perks"] = [base[i] for i in sorted(base)]
    RESULT["new_perks"] = new_ids
    return data


def merge_research(pending, data):
    by_id, where, files = G.load_research()
    idx_of = {p["id"]: p for p in data["perks"]}
    for r in pending.get("removed") or []:
        f = where.get(r["id"])
        if f:
            files[f] = [e for e in files[f] if e.get("perk_id") != r["id"]]
    for pid, entry in (pending.get("research") or {}).items():
        f = where.get(pid)
        if entry is None:
            if f:
                files[f] = [e for e in files[f] if e.get("perk_id") != pid]
            continue
        p = idx_of.get(pid)
        if p is None:
            continue
        entry = json.loads(json.dumps(entry))
        entry["perk_id"] = pid
        entry["idx"] = p["idx"]
        entry["name"] = p["name"]
        if not entry.get("copy_of"):
            entry["base_kind"] = int(p["kind"])
        if f:
            files[f] = [entry if e.get("perk_id") == pid else e for e in files[f]]
        else:
            f = "perks_A_M.json" if p["name"][:1].upper() <= "M" else "perks_N_Z.json"
            files[f].append(entry)
    # names / idx / kind of perks edited in the Perk tab follow into the research rows
    for f, lst in files.items():
        for e in lst:
            p = idx_of.get(e.get("perk_id"))
            if p is None:
                continue
            if e.get("name") != p["name"]:
                e["name"] = p["name"]
            if e.get("idx") != p["idx"]:
                e["idx"] = p["idx"]
            if not e.get("copy_of") and "base_kind" in e and e["base_kind"] != int(p["kind"]):
                e["base_kind"] = int(p["kind"])
    return files


def merge_items(pending):
    """ammo mods + field upgrades: {kind: data}, {kind: research list}"""
    out, res_out = {}, {}
    for kind in ("ammo", "field"):
        pk = ((pending.get("items") or {}).get(kind)) or {}
        data = IG.load_items(kind, create=True)
        IG.sync_from_files(kind, data)
        base = {it["n"]: it for it in data["items"]}
        ids = {it["id"]: it["n"] for it in data["items"]}
        for r in pk.get("removed") or []:
            it = base.get(r["n"])
            if it is None or it["id"] != r["id"]:
                continue
            if it.get("made_by") != "perk_maker":
                raise SystemExit("refused: only %ss made with the Augments Maker can be removed (%d %s)"
                                 % (IG.KIND_WORD[kind], it["n"], it["name"]))
            del base[r["n"]]
            ids.pop(r["id"], None)
        if pk.get("removed"):
            left = sorted(base)
            if left != list(range(1, len(left) + 1)):
                raise SystemExit("refused: only the LAST %s(s) can be removed" % IG.KIND_WORD[kind])
        pend = {it["n"]: it for it in pk.get("items") or []}
        for n in sorted(pk.get("dirty") or []):
            it = json.loads(json.dumps(pend[n]))
            if it["id"] in ids and ids[it["id"]] == n:
                base[n] = it
            elif it["id"] in ids:
                raise SystemExit("refused: %s id %s is already number %d" % (IG.KIND_WORD[kind], it["id"], ids[it["id"]]))
            else:
                old_n = it["n"]
                it["n"] = max(list(base) + [0]) + 1
                base[it["n"]] = it
                ids[it["id"]] = it["n"]
                RESULT["new_perks"].append(IG.TEST_PREFIX[kind] + str(it["n"]))
                RESULT.setdefault("new_items", []).append({"kind": kind, "n": it["n"], "id": it["id"], "was": old_n})
        data["items"] = [base[n] for n in sorted(base)]
        lst = IG.research_entries(kind)
        by_id = {it["id"]: it for it in data["items"]}
        for r in pk.get("removed") or []:
            lst = [e for e in lst if e.get("id") != r["id"]]
        for iid, entry in (pk.get("research") or {}).items():
            if entry is None:
                lst = [e for e in lst if e.get("id") != iid]
                continue
            it = by_id.get(iid)
            if it is None:
                continue
            entry = json.loads(json.dumps(entry))
            entry["id"] = iid
            entry["idx"] = it["n"]
            entry["ref"] = ("bwaug_a_" if kind == "ammo" else "bwaug_f_") + str(it["n"])
            entry["name"] = it["name"]
            if any(e.get("id") == iid for e in lst):
                lst = [entry if e.get("id") == iid else e for e in lst]
            else:
                lst.append(entry)
        for e in lst:
            it = by_id.get(e.get("id"))
            if it is not None and e.get("name") != it["name"]:
                e["name"] = it["name"]
        out[kind] = data
        res_out[kind] = lst
    return out, res_out


# ------------------------------------------------------------------ 2. stage
def run(cmd, cwd=None, timeout=600):
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=cwd, timeout=timeout,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def stage(pending, st):
    os.makedirs(st, exist_ok=True)
    for sub in ("lua", "scripts", "research", "aug_images", "badges", "img_names", "compiled"):
        os.makedirs(os.path.join(st, sub), exist_ok=True)
    # remember what the live files looked like (an edit by someone else during the build stops the copy)
    live = [G.LUA_PERKS, G.GSC_PERKS, G.GSC_PERKTEST, G.LUA_RESEARCH, G.PERKS_JSON, G.ICONS_JSON, G.ICONS_ADDED] + \
           [os.path.join(G.RESEARCH_DIR, f) for f in G.RESEARCH_FILES] + \
           [IG.LUA_AUG, IG.GSC_FU] + list(IG.ITEMS_JSON.values()) + list(IG.RESEARCH_JSON.values())
    seen = {p: mtime(p) for p in live}
    data = merge(pending)
    files = merge_research(pending, data)
    items, ires = merge_items(pending)
    for kind in ("ammo", "field"):
        err = IG.check_contiguous(kind, items[kind]["items"])
        if err:
            raise SystemExit("refused: " + err)
    out = {}
    for kind in ("ammo", "field"):
        dst = os.path.join(st, "items_%s.json" % kind)
        G.write_text(dst, json.dumps(items[kind], indent=1, ensure_ascii=False) + "\n", "\r\n")
        out[IG.ITEMS_JSON[kind]] = dst
    byk = {k: items[k]["items"] for k in items}
    for src, render, sub in ((IG.LUA_AUG, IG.render_lua, "lua"), (IG.GSC_FU, IG.render_gsc, "scripts")):
        txt, nl = G.read_text(src)
        dst = os.path.join(st, sub, os.path.basename(src))
        G.write_text(dst, render(txt, byk), nl)
        out[src] = dst
    # perks.json
    pj = os.path.join(st, "perks.json")
    G.write_text(pj, json.dumps(data, indent=1, ensure_ascii=False) + "\n", "\r\n")
    out[G.PERKS_JSON] = pj
    # Lua + GSC generated blocks
    err = G.check_contiguous(data["perks"])
    if err:
        raise SystemExit("refused: " + err)
    for src, render, sub in ((G.LUA_PERKS, G.render_lua, "lua"), (G.GSC_PERKS, G.render_gsc, "scripts")):
        txt, nl = G.read_text(src)
        dst = os.path.join(st, sub, os.path.basename(src))
        G.write_text(dst, render(txt, data["perks"]), nl)
        out[src] = dst
    # research JSON
    rdir = os.path.join(st, "research")
    for f, lst in files.items():
        dst = os.path.join(rdir, f)
        G.json_dump_like(lst, dst, G.file_style(os.path.join(G.RESEARCH_DIR, f), "\r\n"))
        out[os.path.join(G.RESEARCH_DIR, f)] = dst
    for kind in ("ammo", "field"):
        src = IG.RESEARCH_JSON[kind]
        dst = os.path.join(rdir, os.path.basename(src))
        G.json_dump_like(ires[kind], dst, G.file_style(src, "\r\n"))
        out[src] = dst
    for f in (G.ICONS_JSON, G.ICONS_ADDED):
        if os.path.isfile(f):
            shutil.copy2(f, os.path.join(rdir, os.path.basename(f)))
    # icons into the stage (perk icons, badges, slot pictures) + the staged manifest
    py = sys.executable
    man = os.path.join(rdir, "icons.json")
    aug_st, badge_st = os.path.join(st, "aug_images"), os.path.join(st, "badges")
    icon_files = []
    by_id = {p["id"]: p for p in data["perks"]}
    for r in pending.get("removed") or []:
        code, txt = run([py, os.path.join(G.HERE, "perk_icons.py"), "remove", r["id"], str(r["idx"]), aug_st,
                         "--badge", badge_st, "--manifest", man])
        RESULT.setdefault("remove_files", []).append(r["id"])
    for j in pending.get("icon_jobs") or []:
        p = by_id.get(j["id"])
        if p is None:
            continue
        args = [py, os.path.join(G.HERE, "perk_icons.py"), "perk", p["id"], str(p["idx"]), p["name"], j["symbol"],
                j.get("rgb") or p["rgb"], aug_st, "--manifest", man]
        if j.get("badge"):
            args[-2:-2] = ["--badge", badge_st]
        code, txt = run(args)
        if code != 0:
            step("icon " + p["id"], False, txt.strip()[-400:])
        else:
            icon_files.append(("aug", "bw_aug_perk_%s.png" % p["id"]))
            if j.get("badge"):
                icon_files.append(("badge", "bw_perk_%s.png" % p["id"]))
    for kind in ("ammo", "field"):
        pk = ((pending.get("items") or {}).get(kind)) or {}
        ibid = {it["id"]: it for it in items[kind]["items"]}
        for r in pk.get("removed") or []:
            run([py, os.path.join(G.HERE, "perk_icons.py"), "remove_item", kind, r["id"], str(r["n"]), aug_st, "--manifest", man])
            RESULT.setdefault("remove_item_files", []).append("bw_aug_%s_%s.png" % (kind, r["id"]))
        for j in pk.get("icon_jobs") or []:
            it = ibid.get(j["id"])
            if it is None:
                continue
            code, txt = run([py, os.path.join(G.HERE, "perk_icons.py"), "item", kind, it["id"], str(it["n"]), it["name"], j["symbol"],
                             j.get("rgb") or it["rgb"], aug_st, "--manifest", man])
            if code != 0:
                step("icon " + it["id"], False, txt.strip()[-400:])
            else:
                icon_files.append(("aug", "bw_aug_%s_%s.png" % (kind, it["id"])))
    for j in pending.get("slot_icons") or []:
        code, txt = run([py, os.path.join(G.HERE, "perk_icons.py"), "slot", j["symbol"], j["rgb"], aug_st, "--manifest", man])
        m = re.search(r"slot (\S+)", txt)
        if code != 0 or not m:
            step("slot picture " + j["symbol"], False, txt.strip()[-400:])
        else:
            icon_files.append(("aug", m.group(1) + ".png"))
    # slot pictures the Perk Maker made that no research slot uses any more (e.g. their perk was removed)
    used = {s.get("icon_image") for lst in list(files.values()) + list(ires.values()) for e in lst for s in e.get("slots") or []
            if s.get("icon_image")}
    if os.path.isfile(man):
        with open(man, encoding="utf-8") as fh:
            mj = json.load(fh)
        drop = [k for k, v in (mj.get("detail") or {}).items() if v.get("kind") == "slot_pick" and v.get("made_by") == "perk_maker"
                and k not in used]
        if drop:
            for k in drop:
                mj["detail"].pop(k, None)
                RESULT.setdefault("remove_slot_files", []).append(k + ".png")
            if "counts" in mj:
                det = mj["detail"].values()
                mj["counts"].update({"generated": sum(1 for v in det if v.get("art") == "generated"),
                                     "original_vector": sum(1 for v in det if v.get("source") == "original_vector")})
            raw = open(man, "rb").read()
            G.write_text(man, json.dumps(mj, indent=1, ensure_ascii=True), "\r\n" if b"\r\n" in raw else "\n")
            lst = os.path.join(rdir, "icons_added_files.txt")
            if os.path.isfile(lst):
                txt = open(lst, "rb").read().decode("utf-8")
                keep = [ln for ln in txt.splitlines(True) if os.path.basename(ln.strip())[:-4] not in drop]
                with open(lst, "wb") as fh:
                    fh.write("".join(keep).encode("utf-8"))
    out[G.ICONS_JSON] = man
    if os.path.isfile(os.path.join(rdir, "icons_added_files.txt")):
        out[G.ICONS_ADDED] = os.path.join(rdir, "icons_added_files.txt")
    # the picture names research_to_lua may use: the live folder + the staged new ones (- removed)
    names = os.path.join(st, "img_names")
    for f in os.listdir(names):
        os.remove(os.path.join(names, f))
    # 11-29 13:40 (AUGMENTS agent): the game loads the bw_aug_* icons from the mod's images folder by bare name;
    # research_to_lua.IMG_DIR says which folder it lists - use the same one, in the sandbox as well
    import research_to_lua as R
    img_src = G.MOD_IMAGES if os.path.normcase(os.path.abspath(R.IMG_DIR)).endswith(os.path.normcase(os.path.join("blackwing_menu", "images"))) \
        else G.AUG_IMAGES
    have = set(os.listdir(img_src)) if os.path.isdir(img_src) else set()
    have |= {f for k, f in icon_files if k == "aug"}
    for r in pending.get("removed") or []:
        have.discard("bw_aug_perk_%s.png" % r["id"])
    for f in (RESULT.get("remove_slot_files") or []) + (RESULT.get("remove_item_files") or []):
        have.discard(f)
    for f in have:
        if f.lower().endswith(".png"):
            open(os.path.join(names, f), "wb").close()
    # research Lua (the real generator, pointed at the staged files)
    import research_to_lua as R
    R.DATA, R.OUT, R.IMG_DIR = rdir, os.path.join(st, "lua", os.path.basename(G.LUA_RESEARCH)), names
    R.main()
    rs_nl = G.file_style(G.LUA_RESEARCH, "\n")
    t, _ = G.read_text(R.OUT)
    G.write_text(R.OUT, t, rs_nl)
    out[G.LUA_RESEARCH] = R.OUT
    # perk-test tables (the real generator, pointed at the staged files)
    import perktest_gen as PT
    pt_dst = os.path.join(st, "scripts", os.path.basename(G.GSC_PERKTEST))
    shutil.copy2(G.GSC_PERKTEST, pt_dst)
    PT.GSC, PT.LUA_RESEARCH, PT.LUA_PERKS, PT.JSON_DIR = pt_dst, R.OUT, out[G.LUA_PERKS], rdir
    PT.LUA_AUG = out[IG.LUA_AUG]
    nl = G.file_style(G.GSC_PERKTEST, "\n")
    PT.main([])
    t, _ = G.read_text(pt_dst)
    G.write_text(pt_dst, t, nl)
    out[G.GSC_PERKTEST] = pt_dst
    return data, files, out, icon_files, seen, items, ires


# ------------------------------------------------------------------ 3. checks
def check_items(items, ires, out):
    t, _ = G.read_text(out[IG.GSC_FU])
    known = {"ammo": set(re.findall(r'bw_am_x\("([a-z_0-9]+)"\)', t)), "field": set(re.findall(r'bw_fu_x\("([a-z_0-9]+)"\)', t))}
    lua, _ = G.read_text(out[IG.LUA_AUG])
    pt, _ = G.read_text(out[G.GSC_PERKTEST])
    for kind in ("ammo", "field"):
        lst = items[kind]["items"]
        behs = IG.behaviors(kind, lst, ires[kind])
        names = IG.bo7_names(kind, ires[kind])
        res = {e.get("id"): e for e in ires[kind]}
        n_err = n_warn = 0
        for it in lst:
            probs = [(lvl, msg) for lvl, msg in IG.validate_item(kind, it, lst, behs, names)]
            e = res.get(it["id"])
            if e and not e.get("hide_ours"):
                probs += [(lvl, "research: " + msg) for lvl, n, msg in
                          IG.slot_problems(kind, int(it.get("behavior") or it["n"]), e.get("slots") or [], behs, known[kind])]
            for lvl, msg in probs:
                (RESULT["errors"] if lvl == "ERROR" else RESULT["warnings"]).append(
                    "%s %d %s: %s" % (IG.KIND_WORD[kind], it["n"], it["name"], msg))
                if lvl == "ERROR":
                    n_err += 1
                else:
                    n_warn += 1
        step("%s checks" % IG.KIND_WORD[kind], n_err == 0, "%d items, %d problems, %d warnings" % (len(lst), n_err, n_warn))
        rows, _i, _l, _s, _e = IG.parse_lua(lua, kind)
        ok = [r["n"] for r in rows] == [it["n"] for it in lst]
        step("Augments page %s rows" % IG.LUA_TABLE[kind], ok, "%d rows (want %d)" % (len(rows), len(lst)))
        arr = "bwpt_aug_a" if kind == "ammo" else "bwpt_aug_f"
        got = set(int(x) for x in re.findall(r"level\.%s\[(\d+)\] = " % arr, pt))
        miss = [it["n"] for it in lst if it["n"] not in got]
        step("perk test knows every %s" % IG.KIND_WORD[kind], not miss, ("missing: %s" % miss) if miss else "%d" % len(got))



def check_lua(data, out):
    try:
        from lupa import lua51
    except ImportError:
        step("Lua check (lupa)", False, "lupa is missing for %s (pip install lupa)" % sys.executable)
        return
    L = lua51.LuaRuntime(unpack_returned_tuples=True)
    for p in (out[G.LUA_PERKS], out[G.LUA_RESEARCH]):
        with open(p, encoding="utf-8") as fh:
            src = fh.read()
        try:
            fn = L.eval("function(s, n) local f, e = loadstring(s, n); if not f then return e end; f(); return nil end")
            e = fn(src, os.path.basename(p))
            step("Lua runs: " + os.path.basename(p), e is None, "" if e is None else str(e))
        except Exception as ex:  # noqa: BLE001
            step("Lua runs: " + os.path.basename(p), False, str(ex)[:400])
    if IG.LUA_AUG in out:
        with open(out[IG.LUA_AUG], encoding="utf-8") as fh:
            src = fh.read()
        fn = L.eval("function(s, n) local f, e = loadstring(s, n); if not f then return e end; return nil end")
        e = fn(src, os.path.basename(out[IG.LUA_AUG]))
        step("Lua compiles: " + os.path.basename(out[IG.LUA_AUG]) + " (syntax only: it needs the game to run)", e is None,
             "" if e is None else str(e))
    g = L.globals()
    P = g.BLACKWING_ALL_PERKS
    n = len(P) if P is not None else 0
    ok = n == len(data["perks"])
    bad = []
    for i in range(1, n + 1):
        e = P[i]
        want = data["perks"][i - 1]
        if int(e.idx) != i - 1 or str(e.id) != want["id"] or str(e.name) != want["name"] or str(e.icon) != "bw_perk_" + want["id"]:
            bad.append("row %d" % i)
    step("BLACKWING_ALL_PERKS rows", ok and not bad, "%d rows (want %d)%s" % (n, len(data["perks"]), (", wrong: " + ", ".join(bad[:5])) if bad else ""))
    R = g.BLACKWING_RESEARCH
    miss = []
    for p in data["perks"]:
        it = R.perk[p["id"]] if R is not None else None
        if it is None:
            miss.append(p["id"])
    step("research rows for every perk", not miss, ("missing: " + ", ".join(miss[:8])) if miss else "%d perks" % len(data["perks"]))


def check_gsc(data, out, st):
    if not os.path.isfile(ACTS):  # TOOLS EXE 11-29: a PC without acts.exe still builds, with this note
        note = "checks limited: acts.exe not found (GSC compile check skipped; looked next to the exe, in %s)" % ACTS
        say("SKIP GSC compile - " + note)
        RESULT["steps"].append({"step": "GSC compile", "ok": True, "detail": note})
        RESULT["warnings"].append(note)
        return
    for src in (G.GSC_PERKS, G.GSC_PERKTEST, IG.GSC_FU):
        p = out[src]
        base = os.path.join(st, "compiled", os.path.splitext(os.path.basename(p))[0])
        code, txt = run([ACTS, "-t", "gscc", "-g", "bo7", "-p", "pc", "-o", base, p], cwd=os.path.dirname(ACTS))
        gscc = base + ".gscc"
        if code != 0 or not os.path.isfile(gscc):
            step("GSC compiles: " + os.path.basename(p), False, txt.strip()[-800:])
            continue
        step("GSC compiles: " + os.path.basename(p), True, "%d bytes" % os.path.getsize(gscc))
        asm = base + "_asm"
        if os.path.isdir(asm):
            shutil.rmtree(asm)
        run([ACTS, "-t", "gscd", "-a", "-o", asm, gscc], cwd=os.path.dirname(ACTS))
        zero = 0
        for root, _d, fs in os.walk(asm):
            for fn in fs:
                with open(os.path.join(root, fn), encoding="utf-8", errors="replace") as fh:
                    zero += len(re.findall(r"\bGetZero\b", fh.read()))
        step("no literal zero (GetZero) in " + os.path.basename(p), zero == 0, "GetZero = %d" % zero)
    t, _ = G.read_text(out[G.GSC_PERKS])
    regs = re.findall(r"^    bw_p_reg\(", t, re.M)
    cnt = re.search(r"level\.bw_p_count = (\d+);", t)
    ok = len(regs) == len(data["perks"]) and cnt and int(cnt.group(1)) == len(data["perks"])
    step("GSC perk rows", ok, "bw_p_reg %d, bw_p_count %s (want %d)" % (len(regs), cnt.group(1) if cnt else "?", len(data["perks"])))
    t, _ = G.read_text(out[G.GSC_PERKTEST])
    pids = set(re.findall(r'level\.bwpt_pid\[[^\]]+\] = "([^"]+)";', t))
    miss = [p["id"] for p in data["perks"] if p["id"] not in pids]
    step("perk test knows every perk", not miss, ("missing: " + ", ".join(miss[:8])) if miss else "%d perks" % len(pids))


def check_perks(data, files):
    stock = G.parse_bo7_stock(G.read_text(G.LUA_PERKS)[0])
    research = {}
    for lst in files.values():
        for e in lst:
            research[e.get("perk_id")] = e
    n_err = n_warn = 0
    for p in data["perks"]:
        for lvl, msg in G.validate_perk(p, data["perks"], stock, research):
            if lvl == "ERROR":
                n_err += 1
                RESULT["errors"].append("#%d %s: %s" % (p["idx"], p["name"], msg))
            else:
                n_warn += 1
                RESULT["warnings"].append("#%d %s: %s" % (p["idx"], p["name"], msg))
        e = research.get(p["id"])
        if e and not e.get("copy_of"):
            for lvl, n, msg in G.slot_problems(p["kind"], e.get("slots") or []):
                if lvl == "ERROR":
                    n_err += 1
                    RESULT["errors"].append("#%d %s research: %s" % (p["idx"], p["name"], msg))
                else:
                    n_warn += 1
                    RESULT["warnings"].append("#%d %s research: %s" % (p["idx"], p["name"], msg))
    step("perk checks", n_err == 0, "%d problems, %d warnings" % (n_err, n_warn))


# ------------------------------------------------------------------ 4. apply
import bw_put_in_game  # noqa: E402


@bw_put_in_game.guard("Perk / Augment Maker", shape=lambda t: step("put in the game", False, t), good=lambda _r: all(x["ok"] for x in RESULT["steps"]))
def apply(out, icon_files, seen, st):
    moved = [p for p, t in seen.items() if mtime(p) != t]
    if moved:
        step("nobody else changed the files during the build", False, ", ".join(os.path.basename(p) for p in moved)
             + " changed meanwhile - press Save & Build again")
        return
    stamp = datetime.datetime.now().strftime("%m%d_%H%M")
    bdir = os.path.join(BACKUP_ROOT, stamp + "_perkmaker")
    n = 2
    while os.path.exists(bdir):
        bdir = os.path.join(BACKUP_ROOT, "%s_perkmaker_%d" % (stamp, n))
        n += 1
    os.makedirs(bdir)
    manifest = []
    targets = list(out.items())
    for kind, f in icon_files:
        src = os.path.join(st, "aug_images" if kind == "aug" else "badges", f)
        if kind == "aug":
            # the Assets copy (icons.json / uninstall list) + the mod's images folder (what the game loads, 11-29 13:40)
            targets.append((os.path.join(G.AUG_IMAGES, f), src))
            targets.append((os.path.join(G.MOD_IMAGES, f), src))
        else:
            targets.append((os.path.join(G.MOD_IMAGES, f), src))
    removed_pngs = []
    for pid in RESULT.get("remove_files") or []:
        for d, f in ((G.AUG_IMAGES, "bw_aug_perk_%s.png" % pid), (G.MOD_IMAGES, "bw_aug_perk_%s.png" % pid),
                     (G.MOD_IMAGES, "bw_perk_%s.png" % pid)):
            if os.path.isfile(os.path.join(d, f)):
                removed_pngs.append(os.path.join(d, f))
    for f in (RESULT.get("remove_slot_files") or []) + (RESULT.get("remove_item_files") or []):
        if f.startswith(("bw_aug_slotsym_", "bw_aug_ammo_", "bw_aug_field_")):
            for d in (G.AUG_IMAGES, G.MOD_IMAGES):
                if os.path.isfile(os.path.join(d, f)):
                    removed_pngs.append(os.path.join(d, f))
    for dst, src in targets + [(p, None) for p in removed_pngs]:
        if os.path.isfile(dst):
            rel = re.sub(r"[:\\/]+", "_", dst)
            shutil.copy2(dst, os.path.join(bdir, rel))
            manifest.append({"file": dst, "backup": rel})
        else:
            manifest.append({"file": dst, "backup": None})
    with open(os.path.join(bdir, "RESTORE.txt"), "w", encoding="utf-8") as fh:
        fh.write("Blackwing Perk Maker backup %s. To undo the build: copy each backup file back over 'file'; delete the files "
                 "whose backup is null (they were new).\n" % stamp)
        fh.write(json.dumps(manifest, indent=1))
    RESULT["backup"] = bdir
    say("backup: " + bdir)
    for dst, src in targets:
        if os.path.isfile(dst) and sha(dst) == sha(src):
            continue
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)
        RESULT["changed"].append(dst)
    for p in removed_pngs:
        os.remove(p)
        RESULT["changed"].append(p + " (removed)")
    bad = [dst for dst, src in targets if not os.path.isfile(dst) or sha(dst) != sha(src)]
    step("copied into the game folders", not bad, ("%d files changed" % len(RESULT["changed"])) if not bad else "not equal: " + ", ".join(bad))


def main(argv):
    st = argv[argv.index("--stage") + 1]
    pending = {}
    if "--pending" in argv:
        with open(argv[argv.index("--pending") + 1], encoding="utf-8") as fh:
            pending = json.load(fh)
    do_apply = "--apply" in argv
    try:
        say("1/4 merging your changes with the files as they are now")
        data, files, out, icon_files, seen, items, ires = stage(pending, st)
        step("staged", True, "%d perks, %d ammo mods, %d field upgrades into %s"
             % (len(data["perks"]), len(items["ammo"]["items"]), len(items["field"]["items"]), st))
        say("2/4 checks")
        check_perks(data, files)
        check_items(items, ires, out)
        check_lua(data, out)
        check_gsc(data, out, st)
        changed = [src for src, dst in out.items() if not os.path.isfile(src) or sha(src) != sha(dst)]
        RESULT["would_change"] = changed + ["%s (%s)" % (f, k) for k, f in icon_files]
        say("files that change: %d" % len(RESULT["would_change"]))
        for c in RESULT["would_change"]:
            say("  " + c)
        ok = not RESULT["errors"]
        if do_apply and ok:
            say("3/4 backup + copy")
            apply(out, icon_files, seen, st)
            ok = not RESULT["errors"]
        RESULT["ok"] = ok
        RESULT["applied"] = bool(do_apply and ok)
    except SystemExit as e:
        RESULT["errors"].append(str(e))
        say("STOPPED: %s" % e)
    except Exception as e:  # noqa: BLE001
        import traceback
        RESULT["errors"].append("%s: %s" % (type(e).__name__, e))
        say(traceback.format_exc())
    say("4/4 " + ("ALL CHECKS PASSED" if RESULT["ok"] else "CHECKS FAILED - nothing was copied"))
    print("RESULT " + json.dumps(RESULT), flush=True)
    return 0 if RESULT["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
