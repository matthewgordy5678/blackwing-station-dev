"""Read-only release metadata, launcher preferences and shareable diagnostics."""
import datetime as dt
import json
import os
from pathlib import Path
import queue
import re
import sys
import tempfile
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from urllib.request import Request, urlopen
import webbrowser

import bw_ui as U
import bw_launcher_scan as scan
import blackwing_validate
from bw_launcher_summary_preview import preview

DEFAULT_URL = "https://github.com/matthewgordy5678/blackwing-station-bo7/releases"
NO_NOTES = "No release notes provided."


def repository(url):
    match = re.fullmatch(r"https://github\.com/([\w.-]+)/([\w.-]+)/releases/?", url or DEFAULT_URL)
    if not match or any(x in (".", "..") for x in match.groups()):
        raise ValueError("Expected a GitHub releases URL")
    return "/".join(match.groups())


def fetch(releases_url, timeout=5):
    repo = repository(releases_url)
    req = Request(f"https://api.github.com/repos/{repo}/releases/latest",
                  headers={"User-Agent": "BlackwingStation"})
    with urlopen(req, timeout=timeout) as response:
        data = json.load(response)
    tag = data["tag_name"]
    if not isinstance(tag, str) or not tag.strip():
        raise ValueError("Release has no tag")
    return dict(tag_name=tag, published_at=data.get("published_at") or "",
                html_url=data.get("html_url") or "", body=(data.get("body") or "").strip() or NO_NOTES)


def state(build_version, tag):
    def norm(v):
        return re.sub(r"^v(?=\d)", "", v.strip().lower())
    if "dev" in build_version.lower():
        return "dev"
    value = norm(tag)
    return "same" if value == norm(build_version) and re.search(r"\d", value) else "update"


def _read(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict):
        raise ValueError(f"{path.name} must be a JSON object")
    return data


def _clean(value):
    if not isinstance(value, str) or not value:
        return "none"
    if re.search(r"(?i)(?:token|password|secret|api[_-]?key|authorization)\s*[:=]|gh[pousr]_|github_pat_|://[^/]*@", value):
        return "<REDACTED>"
    return " ".join(value.splitlines()).replace("|", "/")


def summary(base, conversion=None, class_result=None):
    try:
        import build_info as info
        build = (info.BUILD_VERSION, info.BUILD_DATE, info.GIT_COMMIT)
    except ImportError:
        build = ("dev (unfrozen)", "unknown", "local")
    path = base / "launcher_config.json"
    try:
        cfg = _read(path)
    except (OSError, ValueError):
        cfg = {}
    adapters, warning = scan.load_adapters(base / "adapters.json")
    games = cfg.get("mounted_games")
    games = games if isinstance(games, dict) else {}
    try:
        url = "https://github.com/" + repository(cfg.get("releases_url")) + "/releases"
    except (TypeError, ValueError):
        url = "<invalid or private URL omitted>"
    lines = ["BLACKWING STATION | SETTINGS SUMMARY", "", "Build Info",
             "BUILD_VERSION: " + build[0], "BUILD_DATE: " + build[1], "GIT_COMMIT: " + build[2],
             "Runtime: " + ("exe" if getattr(sys, "frozen", False) else "dev (unfrozen)"),
             "BASE_DIR: " + str(base), "", "Launcher Config (launcher_config.json)",
             "check_updates_on_startup: " + str(cfg.get("check_updates_on_startup") is True).lower(),
             "skipped_update_tag: " + _clean(cfg.get("skipped_update_tag")), "releases_url: " + url,
             "", "Adapters Readiness (adapters.json)" + (" [built-in defaults]" if warning else ""),
             "game_key | install | extractor | game path | tool path"]
    for key in sorted(set(adapters) | set(games)):
        if not re.fullmatch(r"[\w.-]{1,80}", key):
            continue
        adapter = adapters.get(key, {})
        folder = games.get(key, "")
        if isinstance(folder, dict):
            folder = folder.get("install_dir") or folder.get("path")
        folder = folder if isinstance(folder, str) else ""
        tool = scan.extractor_status(adapter)
        ok = key in adapters and scan.check_mounted(key, folder, adapter)[0]
        lines.append(" | ".join((_clean(key), "MOUNTED" if ok else "NOT FOUND",
                                 tool["badge"], _clean(folder), _clean(tool["tool_path"]))))
    enc = blackwing_validate.detect_dds_encoder(base, cfg)
    lines += ["", "DDS Encoder: " + ("READY" if enc["ready"] else "MISSING") + " | " + _clean(enc["path"]),
              "Kronos client: " + _clean(cfg.get("kronos_client_dir"))]
    try:
        import bw_game_mounts as mounts
        mounts.merge_defaults(cfg)
        lines += [mounts.mounts_line(cfg), mounts.presets_line(base, cfg)]
    except Exception as exc:                                         # the summary is still written without these two lines
        lines.append("Game Mounts: not read (%s)" % type(exc).__name__)
    if conversion:
        lines.append(blackwing_validate.test_line(conversion))
    lines += ["", "Manifest Health"]
    lines.extend(f"{name}: {status}" for name, status in blackwing_validate.manifest_health(base).items())
    try:
        counts = _read(base / "exports/logs/last_class_selection.json")
        if all(type(counts.get(k)) is int for k in ("passed", "total")):
            lines.append("Offline Class-Selection Tests: {passed}/{total}".format(**counts))
    except (OSError, ValueError):
        pass
    if class_result:
        lines = [s for s in lines if not s.startswith("Offline Class-Selection Tests:")]
        lines.append("Offline Class-Selection Tests: %d/%d" % class_result)
    elif not any(s.startswith("Offline Class-Selection Tests:") for s in lines):
        lines.append("Offline Class-Selection Tests: not recorded")
    return "\n".join(lines) + "\n"


def build_summary_clipboard_text(raw_text, include_paths=False, wrap_fence=True):
    text = raw_text
    if not include_paths:
        rows = []
        for line in text.splitlines():
            if line.startswith("BASE_DIR:"):
                line = "BASE_DIR: <BASE_DIR>"
            elif line.startswith("Kronos client: ") and not line.endswith(": none"):
                line = "Kronos client: <REDACTED_PATH>"
            elif line.startswith("DDS Encoder: READY"):
                line = "DDS Encoder: READY | <REDACTED_PATH>"
            elif " | MOUNTED | " in line or " | NOT FOUND | " in line:
                fields = line.split(" | ")
                line = " | ".join(fields[:3] + ["none" if p == "none" else "<REDACTED_PATH>" for p in fields[3:]])
            rows.append(re.sub(r"(?i)(?:(?<![a-z0-9])[a-z]:[\\/]|\\\\|(?<![a-z0-9])[\\/](?:home|Users)[\\/])[^|\r\n]*", "<REDACTED_PATH>", line))
        text = "\n".join(rows) + ("\n" if text.endswith("\n") else "")
    if wrap_fence:
        tick = chr(96)
        marks = tick * max(3, 1 + max((len(x) for x in re.findall(tick + "+", text)), default=0))
        text = marks + "text\n" + text.rstrip("\r\n") + "\n" + marks
    return text


def copy(window, button, text):
    original = getattr(button, "_normal_label", button.cget("text"))
    button._normal_label = original
    try:
        window.clipboard_clear()
        window.clipboard_append(text)
        window.update()
        if not button.winfo_exists():
            return
        if getattr(button, "_timer", None):
            button.after_cancel(button._timer)
        button.configure(text="Copied!")
        button._timer = button.after(1500, lambda: button.configure(text=original))
    except tk.TclError:
        if window.winfo_exists():
            messagebox.showerror("Clipboard unavailable", "Please try again.", parent=window)


def _window(root, title, size):
    win = tk.Toplevel(root, bg=U.BG)
    win.title(title)
    win.geometry(size)
    win.transient(root.winfo_toplevel())
    win.footer = tk.Frame(win, bg=U.SIDE)
    win.footer.pack(side="bottom", fill="x")
    return win


def _action(parent, text, command, kind="soft"):
    button = U.Button(parent, text=text, kind=kind, command=command)
    button.pack(side="left", padx=4, pady=8)
    return button


def popup(root, release, version, dismiss=None, skip=None):
    tag = release["tag_name"]
    win = _window(root, "Update Available — " + tag, "660x410")
    header = f"Current: {version}  →  Latest: {tag}   {release.get('published_at', '')[:10]}"
    tk.Label(win, text=header, bg=U.BG, fg=U.GOLD, font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=16, pady=12)
    body = release.get("body") or NO_NOTES
    box = tk.Text(win, bg=U.CARD, fg=U.FG, padx=12, pady=8, wrap="word", relief="flat", font=("Segoe UI", 10))
    scroll = ttk.Scrollbar(win, command=box.yview)
    scroll.pack(side="right", fill="y")
    box.configure(yscrollcommand=scroll.set)
    box.pack(fill="both", expand=True, padx=(12, 0), pady=(0, 10))
    box.tag_configure("heading", foreground=U.GOLD, font=("Segoe UI", 11, "bold"))
    for line in body.splitlines():
        box.insert("end", line + "\n", "heading" if line.startswith("#") else "body")
    box.configure(state="disabled")

    def open_release():
        url = release.get("html_url", "")
        if re.fullmatch(r"https://github\.com/[^\s\\]+", url):
            webbrowser.open(url)

    def finish(fn):
        if fn is None or fn(tag) is not False:
            win.destroy()

    win.copy = _action(win.footer, "Copy Notes", lambda: copy(win, win.copy, header + "\n\n" + body))
    _action(win.footer, "Open Release Page", open_release)
    win.dismiss = _action(win.footer, "Dismiss", lambda: finish(dismiss))
    win.skip = _action(win.footer, "Skip This Version", lambda: finish(skip))
    _action(win.footer, "Close", win.destroy)
    return win

class UpdateBadge(tk.Frame):
    def __init__(self, parent, version, url, say, *, base=None, config=None):
        super().__init__(parent, bg=U.SIDE)
        self.base = Path(base) if base else blackwing_validate.base_dir()
        self.config = config if config is not None else _read(self.base / "launcher_config.json")
        self.version, self.url, self.say = version, url, say
        self._dismissed_update_tags = set()
        self.release = None
        self.reset_button = None
        self.busy = False
        self.check_button = U.Button(self, text="Check Updates", kind="ghost", command=lambda: self.check(True))
        self.check_button.pack(side="left")
        self.badge = tk.Label(self, bg=U.SIDE, fg=U.WARN, font=("Segoe UI", 9, "bold"))
        self.badge.bind("<Button-1>", self.show_notes)

    def _display(self, text="", colour=None, active=False):
        self.active = active
        self.badge.configure(text=text, fg=colour or U.DIM, cursor="hand2" if active else "")
        if text:
            self.badge.pack(side="left", padx=3)
        else:
            self.badge.pack_forget()

    def check(self, manual=False):
        if self.busy:
            return
        self.busy = True
        self.check_button.state(["disabled"])
        self._display("CHECKING…")
        messages = queue.Queue()
        url = self.url()
        def request():
            try:
                messages.put(fetch(url))
            except Exception as exc:
                messages.put(str(exc))

        def poll():
            try:
                result = messages.get_nowait()
            except queue.Empty:
                self.after(60, poll)
                return
            self.busy = False
            self.check_button.state(["!disabled"])
            if isinstance(result, str):
                self._display("CHECK FAILED")
                self.say("Offline / check failed: " + result, "warn")
            else:
                self.release = result
                self.refresh(manual)
        threading.Thread(target=request, daemon=True).start()
        self.after(60, poll)

    def refresh(self, manual=False):
        if not self.release:
            return
        tag = self.release["tag_name"]
        if state(self.version, tag) == "same":
            self._display("UP TO DATE", U.GOOD)
        elif not manual and (tag in self._dismissed_update_tags or tag == self.config.get("skipped_update_tag")):
            self._display()
        else:
            self._display("UPDATE: " + tag, U.WARN, True)

    def show_notes(self, event=None):
        if self.active and self.release:
            self.notes = popup(self, self.release, self.version, self.dismiss, self.skip)
            return self.notes

    def _save(self, key, value):
        try:
            blackwing_validate.save_config(self.base / "launcher_config.json", {key: value})
        except (ValueError, OSError) as exc:
            self.say("Could not save update settings: " + str(exc), "bad")
            return False
        self.config[key] = value
        return True

    def dismiss(self, tag):
        self._dismissed_update_tags.add(tag)
        self.refresh()

    def skip(self, tag):
        if not self._save("skipped_update_tag", tag):
            return False
        self._status()
        self.refresh()

    def reset(self):
        tag = self.config.get("skipped_update_tag")
        if tag and self._save("skipped_update_tag", ""):
            self._dismissed_update_tags.discard(tag)
            self._status()
            self.refresh(manual=True)

    def _status(self):
        if self.reset_button is not None and self.reset_button.winfo_exists():
            tag = self.config.get("skipped_update_tag")
            self.skipped.configure(text="Skipped update: " + (tag or "none"))
            self.reset_button.state(["!disabled" if tag else "disabled"])

    def _toggle(self, parent, label, key, default, log=None):
        var = tk.BooleanVar(parent, value=self.config.get(key, default) is True)
        def changed():
            if not self._save(key, var.get()):
                var.set(self.config.get(key, default) is True)
            elif log:
                log("Startup update check " + ("enabled" if var.get() else "disabled"))
        button = ttk.Checkbutton(parent, text=label, variable=var, command=changed)
        button.pack(side="left", padx=5)
        button.value = var
        return button

    def settings_row(self, parent, log):
        frame = tk.Frame(parent, bg=U.SIDE)
        self.skipped = tk.Label(frame, bg=U.SIDE, fg=U.DIM, font=("Segoe UI", 9))
        self.skipped.pack(side="left", padx=6)
        self.reset_button = _action(frame, "Reset Skipped Version", self.reset)
        self.startup = self._toggle(frame, "Check for Updates on Startup", "check_updates_on_startup", False, log)
        self.export = _action(frame, "Export Settings Summary", lambda: self.export_summary(log))
        self._status()
        return frame

    def export_summary(self, log):
        try:
            text = summary(self.base, getattr(self, "conversion", None), getattr(self, "class_result", None))
            logs = self.base / "exports/logs"
            if logs.resolve() != logs.absolute():
                raise OSError("Linked export folders are not supported")
            logs.mkdir(parents=True, exist_ok=True)
            for index in range(100):
                stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
                suffix = f"_{index}" if index else ""
                path = logs / f"settings_summary_{stamp}{suffix}.txt"
                try:
                    with path.open("x", encoding="utf-8", newline="\n") as file:
                        file.write(text)
                    break
                except FileExistsError:
                    continue
            else:
                raise OSError("Too many exports this second")
        except (OSError, ValueError, TypeError, KeyError) as exc:
            self.say("Could not export settings: " + str(exc), "bad")
            return
        log("Saved " + path.name)
        win = self.dialog = _window(self, "Settings Summary", "590x216")
        win.path = path
        tk.Label(win, text="Settings summary saved", font=("Segoe UI", 13, "bold"), fg=U.GOLD,
                 bg=U.BG).pack(anchor="w", padx=16, pady=(12, 3))
        tk.Label(win, text=path.relative_to(self.base).as_posix(), fg=U.FG, bg=U.BG).pack(anchor="w", padx=16)
        tk.Label(win, text="Ready for GitHub or Discord. Latest Log opens the saved file with full paths.",
                 fg=U.DIM, bg=U.BG).pack(anchor="w", padx=16, pady=7)
        options = tk.Frame(win, bg=U.BG)
        options.pack(fill="x", padx=10, pady=6)
        win.wrap = self._toggle(options, "Wrap in Markdown code fence (" + chr(96)*3 + ")", "wrap_summary_in_code_fence", True)
        win.paths = self._toggle(options, "Include local game paths", "include_game_paths_in_summary", False)
        def payload():
            return build_summary_clipboard_text(text, win.paths.value.get(), win.wrap.value.get())
        def show_preview():
            win.viewer = preview(win, payload, win.paths.value, win.wrap.value, copy,
                                 lambda: build_summary_clipboard_text(text, win.paths.value.get(), False))
        def open_file():
            ok, why = blackwing_validate.open_path(path)
            if not ok:
                self.say(why, "bad")
        win.copy = _action(win.footer, "Copy to Clipboard", lambda: copy(win, win.copy, payload()), "primary")
        win.preview = _action(win.footer, "Preview", show_preview)
        win.open = _action(win.footer, "Open File", open_file)
        win.close = _action(win.footer, "Close", win.destroy)
        return win


def smoke(base):
    """Exercise real Tk callbacks in a disposable profile with no network traffic."""
    import time
    import traceback
    global fetch
    root = None
    log = []
    real_fetch, real_open = fetch, blackwing_validate.open_path
    target = Path(base) / "exports/logs"
    target.mkdir(parents=True, exist_ok=True)
    report = target / ("update_smoke_" + dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f") + ".log")
    requests = []
    def mock_fetch(url):
        requests.append(url)
        return dict(tag_name="v2.1", published_at="2026-01-02", html_url=DEFAULT_URL, body="# Hello\n- Release")
    def wait_for_check():
        end = time.monotonic() + 5
        while badge.busy and time.monotonic() < end:
            root.update()
            time.sleep(.02)
        assert not badge.busy
    try:
        U.install("Blackwing Station")
        root = tk.Tk()
        root.geometry("960x300")
        fetch = mock_fetch
        with tempfile.TemporaryDirectory() as folder:
            tmp = Path(folder)
            config = tmp / "launcher_config.json"
            config.write_text('{"unrelated":42,"secret":"DO_NOT_EXPORT"}')
            (tmp / "adapters.json").write_text('{"games":{"demo":{}}}')
            def start():
                cfg = _read(config)
                badge = UpdateBadge(root, "v1", lambda: DEFAULT_URL, lambda t, k: log.append(t), base=tmp, config=cfg)
                badge.pack()
                badge.row = badge.settings_row(root, log.append)
                badge.row.pack()
                root.update()
                if cfg.get("check_updates_on_startup", False) is True:
                    badge.check()
                return badge
            badge = start()
            assert not requests and badge.reset_button.instate(["disabled"])
            badge.check_button.invoke()
            wait_for_check()
            assert badge.active
            notes = badge.show_notes()
            notes.dismiss.invoke()
            assert not notes.winfo_exists() and not badge.active and "skipped_update_tag" not in _read(config)
            badge.check_button.invoke()
            wait_for_check()
            assert badge.active
            notes = badge.show_notes()
            notes.skip.invoke()
            assert _read(config)["skipped_update_tag"] == "v2.1" and not badge.active
            assert not notes.winfo_exists()
            badge.startup.invoke()
            assert _read(config)["check_updates_on_startup"] is True
            badge.row.destroy()
            badge.destroy()
            badge = start()
            wait_for_check()
            assert len(requests) == 3 and not badge.active and not badge._dismissed_update_tags
            badge.release["tag_name"] = "v2.2"
            badge.refresh()
            assert badge.active
            badge.check_button.invoke()
            wait_for_check()
            assert badge.active
            badge.dismiss("v2.1")
            badge.reset_button.invoke()
            assert badge.active and len(requests) == 4 and not badge._dismissed_update_tags
            assert not _read(config)["skipped_update_tag"] and badge.reset_button.instate(["disabled"])
            badge.startup.invoke()
            assert _read(config)["check_updates_on_startup"] is False
            badge.row.destroy()
            badge.destroy()
            badge = start()
            assert not badge.busy and not badge.startup.value.get()
            log.append("PASS dismiss, manual recheck, skip, restart, new tag, reset, startup opt-in and opt-out")
            before = (config.read_bytes(), (tmp/"adapters.json").read_bytes())
            badge.export.invoke()
            win = badge.dialog
            root.update()
            text = win.path.read_text(encoding="utf8")
            assert before == (config.read_bytes(), (tmp/"adapters.json").read_bytes())
            assert "DO_NOT_EXPORT" not in text and "Manifest Health" in text
            assert str(tmp) in text and "Launcher Config" in text and "Build Info" in text and "Adapters Readiness" in text
            opened = []
            blackwing_validate.open_path = lambda path: (opened.append(path) is None, "")
            win.open.invoke()
            assert opened == [win.path]
            win.preview.invoke()
            root.update()
            assert win.viewer.winfo_exists()
            win.copy.invoke()
            assert win.copy.cget("text") == "Copied!"
            assert root.clipboard_get() == build_summary_clipboard_text(text)
            win.paths.invoke()
            win.wrap.invoke()
            root.update()
            assert _read(config)["include_game_paths_in_summary"] and not _read(config)["wrap_summary_in_code_fence"]
            win.copy.invoke()
            win.close.invoke()
            root.update()
            assert root.clipboard_get() == text and not win.winfo_exists()
            assert _read(config)["unrelated"] == 42
            assert win.path.read_text(encoding="utf8") == text
            log.append("PASS export, read-only settings, Preview, Open File dispatch, clipboard, close and retained text")
        return 0
    except Exception:
        log.append(traceback.format_exc())
        return 1
    finally:
        fetch, blackwing_validate.open_path = real_fetch, real_open
        report.write_text("\n".join(log), encoding="utf8")
        if root is not None:
            root.destroy()
