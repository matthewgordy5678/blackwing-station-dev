"""kino v1041 release staging (ai_game_dev_1, 2026-12-20): build the release-candidate copies of the
packer (v1041 + retry/fail-closed/resume + release polish) and the sequential builder (rev 2, LF no BOM).
Sources are read-only; output goes to staged/kino_v1041_release_20261220/tools/. Offline, no linker."""
import hashlib, os, sys
from pathlib import Path

REPO = Path(r"C:\BO7 Kronos\blackwing_bo7_prototype")
REL = REPO / "staged" / "kino_v1041_release_20261220"
SRC_PACKER = REPO / "staged/antigravity_packer_retry_gate_20261220/tools/re/bw_universal_packer.py"
SRC_GATE_TEST = REPO / "staged/antigravity_packer_retry_gate_20261220/tools/re/test_bw_universal_packer_build_gate.py"
SRC_BUILDER = REPO / "staged/claude2_kino_v1041_qa_20261220/tools/bw_sequential_pack_build.py"
SRC_BUILDER_TEST = REPO / "staged/claude2_kino_v1041_qa_20261220/tools/test_bw_sequential_pack_build.py"
CANON = Path(r"D:\BlackwingReview\station2-validation-20261216\vertex-colors-v1041\bw_universal_packer.py")
SHA_SRC_PACKER = "9a9491f62ff6dfc3c142deb0c45239f371fbc8d75c4616bb3691d99139eff2b3"
SHA_CANON = "08a5a1b04e9063c9fb00e7bd6193f2733f1f6563c0f8256e089cdc2a71d15a9d"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


assert sha(SRC_PACKER) == SHA_SRC_PACKER, "staged retry-gate packer changed"
assert sha(CANON) == SHA_CANON, "canonical v1041 packer changed"

text = SRC_PACKER.read_bytes().decode("utf-8")
if "\r\n" in text:
    text = text.replace("\r\n", "\n")


def sub(old, new, count=1):
    global text
    n = text.count(old)
    if n != count:
        raise SystemExit("anchor found %d times (want %d): %r" % (n, count, old[:90]))
    text = text.replace(old, new)


# ---- 1. substitute exclusion (texture substitution quality pass) -------------------------------------
sub(
    "def material_binding(row, manifest_path, image_roots, name, subs_dirs=None):\n"
    '    """-> {role: {"path": p, "binding": "manifest"|"substitute"|"name-convention"} | {"missing": path, ...}}"""\n',
    "def material_binding(row, manifest_path, image_roots, name, subs_dirs=None, subs_exclude=None):\n"
    '    """-> {role: {"path": p, "binding": "manifest"|"substitute"|"name-convention"} | {"missing": path, ...}}\n\n'
    "    subs_exclude: material names that must NOT take a substitute even when the declared albedo file is\n"
    "    missing (2026-12-20: a substitute that changes the material's identity is worse than the neutral\n"
    '    normal-only grey the packer already draws for a missing declared albedo)."""\n',
)
sub(
    "            if role == \"albedo\" and subs_dirs:\n",
    "            if role == \"albedo\" and subs_dirs and name not in (subs_exclude or ()):\n",
)
sub(
    "    subs_dirs = [d for d in (getattr(a, \"texture_subs\", None) or []) if d]\n"
    "    bindings = {m: material_binding(mat_manifest.get(m), stage[\"materials_manifest\"], image_roots, m, subs_dirs=subs_dirs)\n"
    "                for m in stage[\"materials\"]}\n",
    "    subs_dirs = [d for d in (getattr(a, \"texture_subs\", None) or []) if d]\n"
    "    subs_exclude = {s.strip() for s in (getattr(a, \"texture_subs_exclude\", None) or []) if s and s.strip()}\n"
    "    bindings = {m: material_binding(mat_manifest.get(m), stage[\"materials_manifest\"], image_roots, m,\n"
    "                                    subs_dirs=subs_dirs, subs_exclude=subs_exclude)\n"
    "                for m in stage[\"materials\"]}\n"
    "    if subs_exclude:\n"
    "        kept = sorted(m for m in subs_exclude if m in stage[\"materials\"])\n"
    "        print(\"texture-subs excluded (no substitute; neutral normal-only fallback): \" + \", \".join(kept))\n",
)
sub(
    "    m.add_argument(\"--texture-subs\", action=\"append\", default=[],\n"
    "                   help=\"optional folder(s) holding owner-approved substitute albedos (e.g. E:/zm_bo7_propmatch/gw/_subs)\")\n",
    "    m.add_argument(\"--texture-subs\", action=\"append\", default=[],\n"
    "                   help=\"optional folder(s) holding owner-approved substitute albedos (e.g. E:/zm_bo7_propmatch/gw/_subs)\")\n"
    "    m.add_argument(\"--texture-subs-exclude\", action=\"append\", default=[],\n"
    "                   help=\"material name(s) that must never take a substitute (identity-changing rows): they keep the neutral normal-only fallback\")\n",
)

# ---- 2. split: canonical zone / mod-folder names (installer reconciliation) --------------------------
sub(
    "    models = stage[\"models\"]\n"
    "    size = max(1, min(int(a.pack_size), 256))\n",
    "    models = stage[\"models\"]\n"
    "    size = max(1, min(int(a.pack_size), 256))\n"
    "    # 2026-12-20 (release polish): the built zone names come from `build --name <name-prefix>pNN`\n"
    "    # (kmod_bw_kino_v1041_pNN). bw_models.json used to hard-code kmod_bw_<map>_tex_NN, which named a zone\n"
    "    # that is never built. --zone-prefix makes the pack records name the zone that IS built.\n"
    "    zone_prefix = (getattr(a, \"zone_prefix\", None) or \"\").strip()\n"
    "    if zone_prefix:\n"
    "        if not zone_prefix.startswith(\"kmod_\") or len(zone_prefix) + 2 > 63:\n"
    "            raise SystemExit(\"split --zone-prefix must start with kmod_ and leave room for the 2-digit pack number\")\n",
)
sub(
    "            \"zone\": \"kmod_bw_%s_tex_%02d\" % (stage[\"map\"], k),\n"
    "            \"mod_folder\": \"bw_%s_tex_%02d\" % (stage[\"map\"], k),\n",
    "            \"zone\": (zone_prefix + \"%02d\" % k) if zone_prefix else \"kmod_bw_%s_tex_%02d\" % (stage[\"map\"], k),\n"
    "            \"mod_folder\": ((zone_prefix + \"%02d\" % k)[5:] if zone_prefix else \"bw_%s_tex_%02d\" % (stage[\"map\"], k)),\n",
)
sub(
    "    sp.add_argument(\"--pack-size\", type=int, default=250)\n"
    "    sp.set_defaults(fn=cmd_split)\n",
    "    sp.add_argument(\"--pack-size\", type=int, default=250)\n"
    "    sp.add_argument(\"--zone-prefix\", default=\"\",\n"
    "                    help=\"zone name prefix incl. kmod_ (e.g. kmod_bw_kino_v1041_p) so bw_models.json names the built zone\")\n"
    "    sp.set_defaults(fn=cmd_split)\n",
)

# ---- 3. resume: cross-check the restored count against progress.json ---------------------------------
sub(
    "def cmd_build(a):\n",
    "def resume_checkpoint(build, models):\n"
    "    \"\"\"-> (project_path or None, compiled names, note). Returned project is not None only when\n"
    "    progress.json is readable, names an existing project, covers exactly these models, and its\n"
    "    recorded compiled count EQUALS the number of per-model compile reports actually on disk.\n"
    "    A mismatch (e.g. progress.json written by an older packer that lost a model) is not trusted:\n"
    "    the caller recompiles from the material project instead of silently skipping models.\"\"\"\n"
    "    prog = Path(build) / \"progress.json\"\n"
    "    if not prog.is_file():\n"
    "        return None, set(), \"no progress.json\"\n"
    "    try:\n"
    "        p = json.loads(prog.read_text(encoding=\"utf-8\"))\n"
    "        pj = Path(str(p.get(\"project\", \"\")))\n"
    "        if not pj.is_file():\n"
    "            return None, set(), \"progress.json project is missing: %s\" % pj\n"
    "        total = p.get(\"total\")\n"
    "        if total is not None and int(total) != len(models):\n"
    "            return None, set(), \"progress.json total %s != %d models in stage.json\" % (total, len(models))\n"
    "        found = {m[\"name\"] for i, m in enumerate(models)\n"
    "                 if ((Path(build) / (\"x%05d\" % i)) / \"native-model-report.json\").is_file()\n"
    "                 or ((Path(build) / (\"m%05d\" % i)) / \"native-model-report.json\").is_file()}\n"
    "        recorded = p.get(\"compiled\")\n"
    "        if not isinstance(recorded, int) or isinstance(recorded, bool):\n"
    "            return None, set(), \"progress.json has no integer compiled count\"\n"
    "        if recorded != len(found):\n"
    "            return None, set(), (\"resume count mismatch: progress.json says %d compiled, %d model report(s) \"\n"
    "                                 \"on disk; checkpoint not trusted\" % (recorded, len(found)))\n"
    "        return pj, found, \"checkpoint ok: %d of %d\" % (len(found), len(models))\n"
    "    except Exception as exc:                                   # noqa: BLE001 - a bad checkpoint just means no resume\n"
    "        return None, set(), \"unreadable progress.json: %s\" % exc\n"
    "\n"
    "\n"
    "def cmd_build(a):\n",
)
sub(
    "    compiled = set()\n"
    "    if a.resume:\n"
    "        prog = build / \"progress.json\"\n"
    "        if prog.is_file():\n"
    "            try:\n"
    "                p = json.loads(prog.read_text(encoding=\"utf-8\"))\n"
    "                pj = Path(p.get(\"project\", \"\"))\n"
    "                if pj.is_file():\n"
    "                    prev, prev_dir = pj, pj.parent\n"
    "                    compiled = {m[\"name\"] for i, m in enumerate(stage[\"models\"])\n"
    "                                if (build / (\"x%05d\" % i) / \"native-model-report.json\").is_file()\n"
    "                                or (build / (\"m%05d\" % i) / \"native-model-report.json\").is_file()}\n"
    "                    print(\"resuming: %d of %d model(s) already compiled, %d to go\"\n"
    "                          % (len(compiled), len(stage[\"models\"]),\n"
    "                             len(stage[\"models\"]) - len(compiled)))\n"
    "            except Exception:                                       # noqa: BLE001 - a bad checkpoint just means no resume\n"
    "                pass\n",
    "    compiled = set()\n"
    "    if a.resume:\n"
    "        # 2026-12-20 release polish: cross-check progress.json's compiled count against the step reports\n"
    "        # on disk; an inconsistent checkpoint falls back to the material project (recompile all).\n"
    "        pj, found, note = resume_checkpoint(build, stage[\"models\"])\n"
    "        if pj is not None:\n"
    "            prev, prev_dir = pj, pj.parent\n"
    "            compiled = found\n"
    "            print(\"resuming: %d of %d model(s) already compiled, %d to go (%s)\"\n"
    "                  % (len(compiled), len(stage[\"models\"]), len(stage[\"models\"]) - len(compiled), note))\n"
    "        else:\n"
    "            print(\"resume ignored: %s - compiling from the material project\" % note)\n",
)

out = REL / "tools" / "re"
out.mkdir(parents=True, exist_ok=True)
dst = out / "bw_universal_packer.py"
dst.write_bytes(text.encode("utf-8"))
print("packer   :", dst, sha(dst))

# gate test (antigravity's) copied as-is, LF
gt = SRC_GATE_TEST.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
(out / "test_bw_universal_packer_build_gate.py").write_bytes(gt.encode("utf-8"))

# builder rev 2: BOM stripped, LF
t = REL / "tools"
b = SRC_BUILDER.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
(t / "bw_sequential_pack_build.py").write_bytes(b.encode("utf-8"))
bt = SRC_BUILDER_TEST.read_bytes().decode("utf-8-sig").replace("\r\n", "\n")
(t / "test_bw_sequential_pack_build.py").write_bytes(bt.encode("utf-8"))
print("builder  :", t / "bw_sequential_pack_build.py", sha(t / "bw_sequential_pack_build.py"))
print("gate test:", out / "test_bw_universal_packer_build_gate.py", sha(out / "test_bw_universal_packer_build_gate.py"))
print("builder t:", t / "test_bw_sequential_pack_build.py", sha(t / "test_bw_sequential_pack_build.py"))
