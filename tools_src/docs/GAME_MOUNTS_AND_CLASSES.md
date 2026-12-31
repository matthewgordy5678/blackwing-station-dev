# Build a class across games

Use **Create-a-Class** to plan a map, weapons, an operator and a HUD together. **Review Class** checks the local menu and map lists without saving the class, installing content or opening BO7.

From the full Blackwing Station workbench, open the page directly in PowerShell.

```powershell
py -3.12 .\blackwing_launcher.pyw --create-a-class
```

If Station is already open, use **Show all pages** and choose **Create-a-Class**. The public source mirror contains selected tools and requires the rest of the Station workbench to run the desktop launcher.

## Try a mixed class

1. Open **Game Mounts**. Use **Scan Installs** or **Locate** for games you own. Select **Mount** and enable the categories you want from each game. A detected folder only establishes that local markers exist. It cannot verify ownership or grant access.
2. Choose **Refresh Lists** to update the catalog from Blackwing. **Look What Is in My Games** adds names from supported local folders. Scan again after changing a folder. A scan from the old location is discarded.
3. Return to **Create-a-Class**. Choose **Browse** beside **Map** and search for `bo3 kino`. For **Primary** try `bo3 thunder gun` and for **Secondary** try `bo2 blundergat`. Results depend on your own sources and packs.
4. Check the game, status and ID. Press **Enter** or double-click to choose. **Clear slot** removes a pick. **Esc** cancels. Switch off **Include scanned names** to hide names that only came from a scan.
5. Use **Review Class**. When both example guns are available, the menu takes the Thunder Gun and explains why the second gun stays in the preset. Review also lists any selected game modes or map carried over from **Maps & Modes** in the full view.
6. Give the class a name and use **Export Preset**. Reopen it under **Saved Presets**. You can also review an unnamed class.

## What can be sent

| Display | What it means |
| --- | --- |
| Files listed | A menu or pack entry exists. Review checks the local menu again. |
| Scanned name, Pack off, Built, Built unlisted, Converted | These picks can be saved for planning. They stay out of the menu handoff. |
| Registry only | The map has no unique One-Click match for that game and ID. Check **Maps & Modes** and choose **Look again**. |
| Own level files, Host map files, Installed files | The map catalog found files. A host map uses an existing level. Gameplay still needs a separate test. |
| Source off, Unavailable | Check the mounted game, folder and category. Re-select the item if its ID has changed. |

**Send to BO7** is a separate, confirmed action. Keep BO7 closed. The menu accepts an operator and one custom gun. HUD, equipment and perks remain planning choices. Maps go through the existing One-Click workflow, which can require a build and a further confirmation. A class map takes precedence over a map selected elsewhere. A missing class map never silently substitutes another map with the same title.

Presets live in `exports/class_presets/`. The optional `loadout.map` stores a source game and ID. Older classes without a map still load. If you transfer a preset, copy only its JSON and check it against the receiving computer's mounts. A preset carries no game files or installation folders. Keep the machine's launcher settings and mount manifest local.

The picker runs offline. No browser session, account or network service is required for class planning. A successful review establishes file and menu compatibility only. It does not certify native gameplay.
