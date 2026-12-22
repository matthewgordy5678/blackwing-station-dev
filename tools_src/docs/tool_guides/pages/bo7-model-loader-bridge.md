# BO7 Model Loader Bridge (Dry Run)
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\bo7_model_loader_bridge.pyw` · **Window:** BO7 Model Loader Bridge · **Category:** maps
**Registry:** `tools\registry\bo7_model_loader_bridge.json`
**Source:** Registry bo7_model_loader_bridge.json + tools\bo7_model_loader_bridge.pyw source (validate_contract).

## What it is for
Validate a private offline model handoff and check whether a documented BO7 world-model loader contract exists — as a dry run only, writing a local report and never installing or launching anything.

## When to use it
- Someone claims a supported BO7 model loader exists and you want to check the claim against a written contract before believing it.
- You have a private offline model handoff ZIP and want it validated without installing or launching anything.

## Step by step
1. Open the Model Loader Bridge.
2. Choose a private offline model handoff ZIP (read-only — it is not changed).
3. Optionally choose a documented loader contract JSON to check against it.
4. Run the validation and read the local report it writes.
5. A contract only counts if it has: schema blackwing_supported_bo7_model_loader/1; provider, client_version, game_build and documentation filled in; offline_only set to true; all four required features (new_named_static_model, custom_world_materials, custom_world_images, register_without_stock_replacement); and a non-empty accepted_formats list.

## What good output looks like
The report lists the handoff contents as valid and, if a contract was given, lists every required field as present — or names exactly which fields are missing.

## When it fails
- **"Missing or invalid <name>":** A file inside the handoff ZIP is missing or is not valid JSON. Check the named file in the handoff and rebuild it.
- **Contract fields reported missing:** The contract does not describe a supported loader. Do not treat the loader as real until every required field is present — a partial contract is not a loader.
- **No contract at all:** That is the expected state today: there is no documented supported BO7 world-model loader yet. The bridge can only check a contract that exists.

## What it does NOT do
- It never installs or launches anything. It writes a local report only.
- It does not load models into BO7, and it is not a loader. Checking for a contract is not the same as having one — Kronos v1.42 cannot load new models.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: BO7 Model Loader Bridge window
> State to capture: a handoff ZIP chosen, validation run, and the report showing the contract check result
> Save as: `screenshots/bo7-model-loader-bridge-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry bo7_model_loader_bridge.json + tools\bo7_model_loader_bridge.pyw source (validate_contract). If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*
