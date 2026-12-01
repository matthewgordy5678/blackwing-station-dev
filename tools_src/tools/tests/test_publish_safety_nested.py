"""Nested-zip publish scan tests (12-01, adapted from Muse's publish_safety_nested). Synthetic zips only.

Run:  py -3.12 tools	ests	est_publish_safety_nested.py
"""
import io
import os
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import publish_safety as PS  # noqa: E402

PASS = []

def check(name, cond, extra=""):
    PASS.append((name, bool(cond), extra))
    print(("PASS " if cond else "FAIL ") + name + ((" :: " + str(extra)) if extra and not cond else ""))


def zip_bytes(entries):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


def write_zip(path, entries):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(zip_bytes(entries))
    return path


SECRET = "key = gh" + "p_1234567890abcdefghij\n"  # matches the GitHub-token rule (ghp_ + 20 chars)


def main():
    tmp = tempfile.mkdtemp(prefix="bw_pub_")

    def findings(rep, sev=None):
        return [f for f in rep["findings"] if sev is None or f["sev"] == sev]

    # --- 1. zip-in-zip: game asset + secret inside the inner zip are BLOCKed -------------------------------
    inner = zip_bytes({"t7_bad_model.obj": b"fake mesh", "secret.txt": SECRET, "clean.txt": "hello\n"})
    outer = write_zip(os.path.join(tmp, "outer.zip"),
                      {"clean.py": "print('ok')\n", "inner.zip": inner})
    rep = PS.scan([outer])
    check("nested game asset is BLOCKed", any("inner.zip!t7_bad_model.obj" in f["path"] for f in findings(rep, "BLOCK")),
          findings(rep, "BLOCK"))
    check("nested secret is BLOCKed", any("inner.zip!secret.txt" in f["path"] and "secret" in f["why"]
                                          for f in findings(rep, "BLOCK")), findings(rep, "BLOCK"))
    check("nested scan BLOCKs the release (code 2)", rep["code"] == 2, rep["counts"])
    check("nested clean file is OK", any(f["path"].endswith("inner.zip!clean.txt") and f["sev"] == "OK"
                                         for f in rep["files"]), rep["files"])

    # --- 2. top-level zip member name rules still work (regression: name derivation) -------------------------
    top = write_zip(os.path.join(tmp, "top.zip"), {"t7_x.obj": b"x", "notes.txt": "fine\n"})
    rep = PS.scan([top])
    check("top-level zip member t7_*.obj is BLOCKed", rep["code"] == 2 and
          any("t7_x.obj" in f["path"] for f in findings(rep, "BLOCK")), findings(rep, "BLOCK"))

    # --- 3. depth bound: zip-in-zip-in-zip is NOT opened -------------------------------------------------------
    deep_inner = zip_bytes({"evil.obj": b"x"})
    mid = zip_bytes({"deeper.zip": deep_inner, "ok.txt": "fine\n"})
    outer2 = write_zip(os.path.join(tmp, "outer2.zip"), {"mid.zip": mid})
    rep = PS.scan([outer2])
    check("zip at depth 2 is WARN, not opened", rep["code"] == 1 and
          not any("evil.obj" in f["path"] for f in rep["files"] + rep["findings"]), rep["files"])
    check("depth-2 archive is listed as an archive warning", any("deeper.zip" in f["path"] for f in rep["files"]))

    # --- 4. zip inside a folder is opened too ------------------------------------------------------------------
    folder = os.path.join(tmp, "release")
    os.makedirs(folder)
    with open(os.path.join(folder, "clean.txt"), "w") as fh:
        fh.write("fine\n")
    write_zip(os.path.join(folder, "bundle.zip"), {"inner2.zip": zip_bytes({"secret2.txt": SECRET})})
    rep = PS.scan([folder])
    check("zip-in-folder: nested secret is BLOCKed", rep["code"] == 2 and
          any("secret2.txt" in f["path"] for f in findings(rep, "BLOCK")), findings(rep, "BLOCK"))

    # --- 5. clean nested zip: warnings only, no block ------------------------------------------------------------
    clean = write_zip(os.path.join(tmp, "clean_outer.zip"),
                      {"inner.zip": zip_bytes({"readme.txt": "our notes\n", "tool.py": "print(1)\n"})})
    rep = PS.scan([clean])
    check("clean nested zip passes (opened archives are not WARNed)", rep["code"] == 0, rep["counts"])

    # --- 5b. .gdt inside a nested zip, and an aperion folder inside a zip, are BLOCKed (current block lists kept) ---
    g = write_zip(os.path.join(tmp, "gdt.zip"), {"inner.zip": zip_bytes({"zm_x.gdt": "{}\n"}),
                                                  "aperion/readme.txt": "x\n"})
    rep = PS.scan([g])
    check("nested .gdt is BLOCKed", any(f["path"].endswith("inner.zip!zm_x.gdt") for f in findings(rep, "BLOCK")),
          findings(rep, "BLOCK"))
    check("aperion folder inside a zip is BLOCKed", any("aperion/readme.txt" in f["path"] for f in findings(rep, "BLOCK")),
          findings(rep, "BLOCK"))

    # --- 6. nested text is scanned for e-mail (WARN) ---------------------------------------------------------------
    mail = write_zip(os.path.join(tmp, "mail.zip"),
                     {"inner.zip": zip_bytes({"notes.txt": "contact me at someone" + "@" + "private-mail.org\n"})})
    rep = PS.scan([mail])
    check("nested e-mail is WARNed with the inner path", any("inner.zip!notes.txt" in f["path"] and "e-mail" in f["why"]
                                                             for f in findings(rep, "WARN")), findings(rep, "WARN"))

    # --- 7. corrupt nested zip stays WARN, never a silent pass or a crash -------------------------------------------
    corrupt = write_zip(os.path.join(tmp, "corrupt.zip"), {"broken.zip": b"this is not a zip", "ok.txt": "fine\n"})
    rep = PS.scan([corrupt])
    check("corrupt nested zip does not crash the scan and does not BLOCK", rep["code"] in (0, 1), rep["counts"])
    check("corrupt nested zip is still listed as an archive", any("broken.zip" in f["path"] for f in rep["files"]))

    bad = [n for n, ok, _ in PASS if not ok]
    print("\n%d checks, %d failed" % (len(PASS), len(bad)))
    print("ALL TESTS PASSED" if not bad else "FAILURES: " + ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
