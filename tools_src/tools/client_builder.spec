# PyInstaller spec: package the registered Client Builder, shared helpers, and sibling client package.
import json
from pathlib import Path

repo = Path(SPECPATH).resolve().parent
tools = repo / "tools"
client = repo.parent / "blackwing_client"
registry = json.loads((tools / "registry" / "blackwing_client_builder.json").read_text(encoding="utf-8-sig"))


def resolve_entry_path(raw):
    rel = Path(str(raw).replace("\\", "/"))
    if rel.parts and rel.parts[0].casefold() == "tools":
        return repo / rel
    if rel.parts and rel.parts[0].casefold() == "data":
        return repo / rel
    tool_candidate = tools / rel
    return tool_candidate if tool_candidate.is_file() else repo / rel


def bundle_destination(path):
    return path.relative_to(repo).parent.as_posix()


registered = []
for raw in [*(registry.get("helpers") or []), *(registry.get("data_files") or [])]:
    path = resolve_entry_path(raw)
    if path.is_file():
        registered.append((str(path), bundle_destination(path)))
datas = list(dict.fromkeys(registered))
hiddenimports = [
    "blackwing_client.app", "blackwing_client.core", "blackwing_client.companion", "blackwing_client.tool_packages",
    "bo7_native.runtime_sdk", "bo7_native.multi_backend_sdk", "bo7_native.modular_room_adapter", "bo7_native.world_compiler", "bo7_native.full_pipeline", "bo7_native.script_compat_layer", "bo7_native.xmodel_payload_adapter",
    "bw_material_converter", "bw_lighting_converter", "bw_build_cache", "map_build_cache",
    "loader_contract", "prepare_handoff", "bo3_map_intermediate", "port_bo3_map_oldcod", "bw_compat", "bw_paths",
    "bo7_hybrid_surface", "optimize_camo_wall_packing", "world_selector",
]
pathex = [str(tools)]
for raw in registry.get("python_paths") or []:
    path = (repo / str(raw)).resolve()
    if path.is_dir():
        pathex.append(str(path))
for item in registry.get("package_files") or []:
    if not isinstance(item, dict):
        continue
    source = (repo / str(item.get("path", ""))).resolve()
    destination = Path(str(item.get("destination", "").replace("\\", "/")))
    if destination.is_absolute() or ".." in destination.parts:
        raise ValueError(f"Unsafe Client Builder package destination: {destination}")
    if not source.is_file():
        continue
    if destination.suffix.casefold() == ".py":
        module = ".".join(destination.with_suffix("").parts)
        if module.endswith(".__init__"):
            module = module[:-len(".__init__")]
        if module and module not in hiddenimports:
            hiddenimports.append(module)
    else:
        datas.append((str(source), destination.parent.as_posix()))
a = Analysis([str(tools / "client_builder.pyw")],
             pathex=pathex, binaries=[], datas=datas, hiddenimports=hiddenimports,
             hookspath=[], hooksconfig={}, runtime_hooks=[], excludes=["matplotlib", "scipy", "pandas", "pytest"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="Blackwing Client Builder",
          debug=False, bootloader_ignore_signals=False, strip=False, upx=True, console=False)
