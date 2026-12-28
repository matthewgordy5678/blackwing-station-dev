# Station tool library

Press **Ctrl+K** anywhere in Station to start a fresh tool search. Home also shows up to two one-click shortcuts. Pinned tools come first, followed by recent tools. Repeat checks reuse syntax results only for files with identical contents in the same session.

Open **Tools** from the sidebar or **Find a tool** on Home. Both launcher views include the library. Press **Ctrl+F** on Tools to search. Escape clears the search. Enter opens a single matching tool. It does nothing on an empty or ambiguous search.

- Try **all enemies** for Movement Tool or **missing objects** for One-Click Map.
- Pin a tool for quick access from Station, All Tools, Map Studio or Character Studio. Each studio shows only its own tools. Choose **Recent** for the last 12 matching entries.
- **Open** shows windows started by this Station session. Other processes and embedded studio tabs are tracked separately.
- **Check tools** rereads the local menu and registry, discovers new Python windows and checks syntax, missing files and selected local helpers. It never imports or runs a tool. Use **Needs attention** for findings and recent launcher failures. Select the card for details. **Retry** checks the files again before opening.
- A clean scan does not prove that every required package, external program or game works. Tool launches retain their usual checks and prompts.

Pins and recent launch times stay under `exports/tool_preferences` on this PC. Scanning writes `exports/tool_checks/blackwing_all_tools_manifest.json` for the existing Station 2 PC manifest importer. The inventory contains tool names, relative script names and file-check status. It omits raw errors, absolute paths and usage data. Station 2 treats these entries as awaiting review. No files are uploaded by the check.

## Maintenance

Each tool has a window in `tools` with an identifier-style filename ending in `.pyw`. Define groups using literal data in the studio menus. The library reads these declarations without executing them. A window that has no menu entry appears under **More tools**. Aliases and the helper button are excluded.

Run `py -3.12 -B blackwing_launcher.pyw --smoke-tools` from the project root to test the Tools controls with temporary preferences and a simulated launch. The result is in `exports/logs/smoke_tools.json`. The packaged launcher accepts the same flag.
