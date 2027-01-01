# EXE build checks

Open **Studio Health** and choose **Check builds**. From a source workbench, run `py -3.12 -B tools/studio_health.pyw`. The first screen checks the current computer without opening the game, starting a build, reading the Drive mirror or scanning the whole workbench. Use **Show JSON** for the underlying readings. **Save report** saves that same JSON locally.

## Read the drive table

**Available** is free space after other active reservations. **Required** includes the volume floor plus this job's estimate. Scratch uses the existing build estimate, currently 5 GiB. Output uses 1 GiB. They are added once if both folders resolve to the same volume. Junctions are resolved before checking capacity.

**Short by** rounds up to the next hundredth of a GiB. A dash means there is no measured shortfall. Read the reason below the table as well. A drive may still require approval, or its capacity may be unknown. No check moves, deletes or frees files.

The machine-wide C and F reserves, the destination policy, Gaming Mode, the game and launcher, CPU, RAM and the shared build queue can all hold a job. A clear result applies to that moment. Each packaging job checks again with the queue slot held, then reserves its scratch and output budget.

The summary shows sampled CPU use, available memory and the number waiting when the queue is busy. Packaged Studio Health checks machine resources. The source builder checks PyInstaller in its own Python environment. Model Viewer checks for holds before importing the model libraries and running the bundle test.

## Preview from the workbench

```powershell
py -3.12 -B tools/studio_health.py --build-check
py -3.12 -B tools/build_all_exes.py --check
py -3.12 -B tools/build_all_exes.py --list
py -3.12 -B tools/build_all_exes.py --only overnight_tester --dry-run
py -3.12 -B tools/build_extra_exes.py --dry-run
```

Use `--check --only <id>` to include the selected tool's input and edit-lock checks. Use `--out` to check a specific EXE folder. Planning creates no hooks, output directories or queue tickets. A preview can show an edit-locked tool and names the hold. The real builder skips locked inputs by default.

When multiple registry IDs share an EXE, selecting either ID includes both sets of helpers. A bare helper name resolves in `tools` first, then at the workbench root. Missing helpers still block the affected package. Unknown or empty selections stop the command so a typo cannot quietly change the release contents.

The main and supplemental Windows builders, both Model Viewer shortcuts, the Station batch launcher build and **rebuild-outdated** use these checks. The Station batch file requires the full workbench. Direct invocations of PyInstaller or the separate portable Station Python recipe are outside this wrapper.

## During a build

- `--jobs` allows up to four planning workers. Packaging, smoke tests and promotion use a single shared slot. A busy queue returns a hold instead of starting a second heavy build.
- If the game or its launcher opens during packaging, the watcher pauses the packaging child and its descendants. It waits for a quiet interval after the game signal clears. An unreadable game state also holds work.
- A build started through **rebuild-outdated** leaves running apps open. Save your changes and close the affected tool before retrying. A stale report, failed child, missing EXE or hash mismatch cannot confirm a new build.
- Each tool gets a private candidate. The builder checks the selected smoke test and source hashes before promotion. Studio Health exercises its drive table and JSON switch in a hidden window. A generic startup marker counts only after a clean exit. A custom spec with no smoke command still needs separate packaged verification.
- A successful replacement saves the previous EXE under `build_backups` and records its path. The main report is `build_report.json` and supplemental tools use `extra_build_report.json`. Keep the backup until the new EXE has passed its feature checks.

Exit 75 means the job is on hold. Resolve the stated cause, check again, then retry the same selection with `--skip-unchanged` to reuse verified outputs. Exit 1 covers errors or skipped tools. Exit 3 identifies a missing PyInstaller environment during a build. No dependencies are installed automatically.

Set `BW_EXE_BUILDS=0` in the current session to stop guarded packaging while keeping checks and previews available. Unset it to return to normal checks. This switch cannot override Gaming Mode or storage limits.

## Evidence and rollback

**Upgrade tracker + Drive SHA-256** compares local and mounted files and lists tools whose EXEs differ. A missing file, an unreadable cache or an old audit is distinct from a fresh hash mismatch. If the mount disconnects, the last audit stays available as history and the summary warns that the refresh could not run. Check remote Drive file metadata separately for cloud replication. None of these checks establish in-game compatibility.

For an EXE rollback, close the tool, preserve the current file and restore the verified backup shown in its report. Check the restored hash against the previous release record. For source rollback, use the timestamped backup manifest recorded in the workbench handoff. Check for newer edits before restoring any file.
