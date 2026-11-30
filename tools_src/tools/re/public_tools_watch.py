"""Watch for PUBLIC releases of map/zone tools that could load real BO3-style maps into BO7.

Owner rule (11-29): never ASK the community for private tools; using a PUBLIC release is fine.
Run:  py -3 -I public_tools_watch.py      (exit 2 = something new that looks like a release)
Watched:
  - hinatyu "CoD-Engine ZoneTool / FF Editor" (WaW Der Riese -> BO7 PoC, 2026-11-29, not released)
  - GitHub repos mentioning zonetool + bo7 / iw9 / t10
State is kept in public_tools_watch_state.json next to this file.
"""
import json, os, re, sys, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "public_tools_watch_state.json")
UA = {"User-Agent": "tools-watch/1.0"}
RELEASE_WORDS = re.compile(r"\b(release|released|download|github|public|out now|v\d+\.\d+)\b", re.I)


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def check_github(seen):
    hits = []
    for q in ("zonetool bo7", "zonetool t10 zombies", "hinatyu zonetool", "ff editor bo7 fastfile"):
        try:
            d = get("https://api.github.com/search/repositories?q=" + urllib.parse.quote(q) + "&sort=updated")
        except Exception as e:
            print(f"github '{q}': skipped ({e})")
            continue
        for it in d.get("items", [])[:10]:
            key = it["full_name"]
            if key not in seen:
                seen.append(key)
                hits.append(f"GitHub repo: {key} - {it.get('description') or ''} ({it['html_url']})")
    return hits


def check_hinatyu(seen):
    hits = []
    try:
        d = get("https://api.fxtwitter.com/hinatyu")
        user = d.get("user", {})
        print(f"hinatyu: {user.get('tweets', '?')} posts")
    except Exception as e:
        print(f"hinatyu profile: skipped ({e})")
    return hits


def main():
    import urllib.parse  # noqa: F401  (used above)
    st = {"github_seen": [], "notes": []}
    if os.path.exists(STATE):
        st = json.load(open(STATE, encoding="utf-8"))
    first_run = not st.get("github_seen")
    hits = check_github(st["github_seen"]) + check_hinatyu(st.get("notes", []))
    json.dump(st, open(STATE, "w", encoding="utf-8"), indent=2)
    if first_run:
        print(f"baseline saved ({len(st['github_seen'])} repos known); nothing flagged on the first run")
        return 0
    if hits:
        print("NEW:")
        for h in hits:
            print("  " + h)
        return 2
    print("nothing new")
    return 0


if __name__ == "__main__":
    import urllib.parse
    sys.exit(main())
