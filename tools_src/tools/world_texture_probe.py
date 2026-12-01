"""Export an experimental Ashes world texture probe as a ZIP."""
import argparse
import io
import json
from pathlib import Path
import zipfile

from PIL import Image, ImageOps


MOD_ID = "bw_ashes_fence_probe"
SLOT = "fence_garden_metal_set_m0_v2"
HASH_SLOT = "32b33bfc9c052bb7"
RESULT = "In Kronos v1.42 the named PNG registered, and the fence looked unchanged."
HASH_RESULT = "The hash filename variant is awaiting an in-game result."


def export_probe(source, output, *, by_hash=False):
    mod_id = "bw_ashes_fence_hash_probe" if by_hash else MOD_ID
    slot = HASH_SLOT if by_hash else SLOT
    title = "Ashes Fence Image Hash Probe" if by_hash else "Ashes Fence Texture Probe"
    with Image.open(source, formats=["PNG"]) as image:
        mask = ImageOps.autocontrast(image.convert("L"))
        mask = mask.resize((256, 256), Image.Resampling.NEAREST).convert("RGBA")
    pixels = io.BytesIO()
    mask.save(pixels, format="PNG")
    metadata = {"name": title, "author": "Blackwing", "version": "1"}
    notes = (
        "Experimental world layer-mask test for Ashes of the Damned in Standard mode.\n"
        + RESULT + "\n"
        + (HASH_RESULT + "\n" if by_hash else "") + "\n"
        "Confirm the stock fence_garden_metal_06 is visible before enabling the probe.\n"
        "Use one probe variant per run. Extract the mod folder, enable it, restart, and compare the same fence.\n"
        "A visible pattern change is the pass condition. Disable the probe after the comparison.\n"
    )
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("README.txt", notes)
        archive.writestr(mod_id + "/mod.json", json.dumps(metadata, indent=2) + "\n")
        archive.writestr(mod_id + "/images/" + slot + ".png", pixels.getvalue())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("png", type=Path)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--by-hash", action="store_true", help="Use the BO7 image hash as the PNG filename.")
    args = parser.parse_args()
    try:
        export_probe(args.png, args.zip, by_hash=args.by_hash)
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        parser.exit(1, "Texture probe export failed: %s\n" % exc)
    print("Exported %s" % args.zip)
    print(RESULT)
    if args.by_hash:
        print(HASH_RESULT)


if __name__ == "__main__":
    main()
