# BO7 Model Loader Bridge (dry run)

The bridge reads the validated Harvest handoff, verifies its declared file hashes, checks the `bw_barrel` stream evidence, and reports whether a supported loader contract is available. It only writes a JSON report chosen by the user. It has no install, injection, game-launch, or `--apply` path.

## Current result

The current local capability audit records scripts and UI assets, but no documented Kronos interface for registering a new world model, material, or image. Therefore the bridge reports `blocked_no_supported_loader_contract`. The barrel's diagnostic mesh streams and matching textures are preparation evidence, not a native package.

## Future contract input

If Kronos publishes a supported interface, provide a JSON declaration shaped like this (fill only from the provider's documentation):

```json
{
  "schema": "blackwing_supported_bo7_model_loader/1",
  "provider": "Kronos",
  "client_version": "documented version",
  "game_build": "documented BO7 build",
  "documentation": "path or URL to the official supported interface documentation",
  "offline_only": true,
  "accepted_formats": ["documented input format"],
  "features": [
    "new_named_static_model",
    "custom_world_materials",
    "custom_world_images",
    "register_without_stock_replacement"
  ]
}
```

A declaration only enables a later format-specific adapter review. It does not prove the barrel package is accepted or renders. The main-PC tester still verifies it in an offline match. Terrain collision and zombie navmesh remain separate capabilities.
