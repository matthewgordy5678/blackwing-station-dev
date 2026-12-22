# One-Click Release
**Status:** Final — grounded in the registry entry and the tool's own help text at dev HEAD `b4b3578`.
**Tool:** `tools\release_maker.pyw` · **Window:** Blackwing One-Click Release · **Category:** release
**Registry:** `tools\registry\release_maker.json`
**Source:** Registry release_maker.json.

## What it is for
A guided BO7 release in one window: checks, backup, Drive zip and change-notes draft — dry run by default, with Arm + confirm needed to actually do it.

## When to use it
- You are cutting a release of the mod.
- You want the release check, the GSC + Lua checks, the backup and the Drive zip done in one guided pass.

## Step by step
1. Close BO7. Turn every test switch off (use the Control Panel).
2. Open One-Click Release.
3. Run the release check. Then the GSC check (0 GetZero) and the Lua checks.
4. Let it back up, then build the Drive zip. It reports size and count, and warns if the zip grew by more than 10%.
5. Read the change-notes draft it writes, and fix anything it flags.
6. Dry run is the default. To actually do it, Arm and then confirm — "Do it" needs both.
7. The BO7 mods release plan: it zips the mod folders with README / credits / changes / install + undo, runs the publish safety scan (publish_safety.py: BLOCKs game assets and secrets, WARNs private info; exit 0 / 1 / 2), and writes the GitHub + Drive upload commands as a dry-run plan only.
8. Release history is kept in data\release\history.json.

## What good output looks like
All checks pass, the zip is built with its size/count reported, the publish safety scan exits 0, and the plan lists the GitHub + Drive upload commands for the operator to run.

## When it fails
- **Publish safety scan BLOCKs something:** A game asset or a secret is in the release. Remove the flagged file before you retry — a BLOCK is not a warning you can ignore.
- **Publish safety scan WARNs private info:** Read what it flagged. Remove or redact it before the release goes anywhere.
- **The zip grew by more than 10%:** That is a warning, not a failure — but check what got bigger before you ship it.
- **A test switch is still on:** The release check flags it. Turn it off (Control Panel) and run the check again.

## What it does NOT do
- It never uploads to Steam or Workshop.
- It never runs gh / push / the Drive copy itself. It writes the upload commands as a dry-run plan only — the operator runs them.

## Screenshot slot
> **[SCREENSHOT SLOT — to capture on the PC]**
> Window: Blackwing One-Click Release window
> State to capture: release check green, the Drive zip built with size and count shown, and the dry-run plan with the GitHub + Drive upload commands visible
> Save as: `screenshots/one-click-release-01.png`
>
> No screenshot is included in this guide yet: there is no display in the
> offline build environment, so screenshots are never faked here. The PC
> operator captures this exact window and state — see
> [SCREENSHOT_CHECKLIST.md](../SCREENSHOT_CHECKLIST.md).

---
*Grounded in: Registry release_maker.json. If the tool has changed since this page was written, its current file in `tools\registry\` is right, not this page.*

## Permanent tool-upgrade release gate

Before calling a development phase complete, check the Studio Health upgrade tracker. Integrate applicable improvements into existing GUIs; preserve backups and changelogs; run relevant regressions; rebuild each affected EXE; test packaged behavior; sync changed source and binaries to their existing Drive locations; and record SHA-256 verification. Keep offline, standalone, hybrid BO7, and native BO7 evidence separate. Read the permanent project rules before every release.

## Online/offline release checks

- Preserve the offline Windows workflow and test it without network access.
- Test browser/LAN operations only with bounded, authenticated inputs; record whether testing was loopback-only or verified from a second device.
- For project snapshots, record local archive CRC/SHA-256 separately from remote Google Drive existence/revision/hash.
- Do not package credentials, tokens, personal contact details, or absolute machine paths.
- Mark accounts, cloud collaboration, remote builders, lobbies, servers, and live BO7 separately. Leave unimplemented or unverified states explicit.
- No public service, paid hosting, Internet-facing port, or BO7 launch is part of release smoke tests without separate authorization.
