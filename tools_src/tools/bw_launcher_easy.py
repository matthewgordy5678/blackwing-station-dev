"""bw_launcher_easy.py - the easy side of the Blackwing launcher (owner 2026-12-27: "upgrade it so it easier to use that a
10 year old could understand how to use it"). An add-on: blackwing_launcher.pyw calls attach(app) once, at the end of
Launcher.__init__. It adds

  Home          numbered steps with big buttons: who you are, your gun, your maps, Send to BO7, Play
  Maps          (simple view) only what a player needs: the maps in the game, and the finished ones with one button
  Help          short questions and answers in plain words
  simple view   the side bar shows Home, Games, Characters, Guns, Maps, Blackwing AI and Help. "Show all pages" brings every page back.

Nothing is taken away: every page, button and command line flag of the launcher works as before.
It never writes into the game. It only presses what the launcher's own buttons press (game_send, start_game, pick_map,
put_into_bo7, game_undo) and keeps one setting in launcher_config.json: "simple_view".
The words on screen are checked against what the code really does; see WORDS at the end before changing one.
"""
import json
import sys
import threading
import tkinter as tk

import bw_launcher_groups as G
import bw_launcher_self as own_file
import bw_match_report as report
import bw_ui as U

SIMPLE = (("home", "Home"), ("tools", "Tools"), ("bringgames", "Games"), ("extinction", "Extinction"), ("quiet_line", "Campaign"), ("ghosts_campaign", "Ghosts Campaign"), ("ghosts2", "Ghosts 2"), ("l4d", "Left 4 Dead 1 & 2"), ("toontown", "Toontown (BO7 4x)"), ("battlefront2_2005", "Battlefront II (BO7 4x)"), ("battlefront3_2008", "Battlefront III (BO7 4x)"), ("lego_star_wars", "LEGO Star Wars (BO7 4x)"), ("halo_mcc", "Halo MCC (BO7 4x)"), ("ghosts_extinction_bo7", "Extinction (BO7 4x)"), ("stock_zone_tools", "Stock Zone Tools"), ("operators", "Characters"), ("armory", "Guns"), ("mymaps", "Maps"), ("blackwingai", "Blackwing AI"), ("help", "Help"))
SHORT = {"": "All", "Star Wars heroes": "Star Wars", "LEGO Star Wars": "LEGO", "The Old Republic": "Old Republic", "Knights of the Old Republic": "KOTOR", "Call of Duty and more": "Call of Duty"}
IN_GAME = ("own_level", "over_bo7_map", "in")          # the words of the launcher's MAP_LOOK that mean "BO7 has this map now"
SHOW_ALL, SHOW_SIMPLE = "Show all pages", "Simple view"
PLAIN_WORDS = (("Pick a map, a game mode, a gun or an operator first.", "Pick a character or a gun first."), ("The operators in your game", "The characters in your game"), (" on Maps & Modes", " on Maps"),
               (" on the Game Mounts page first", ": press Show all pages, then Game Mounts"), ("The Weapon Tool on the Tools page can put it in", "Open Tools: the Weapon Tool can put it in"))
HINTS = {"home": "Do the steps from top to bottom. The gold step is always the next one.", "bringgames": "Pick a game. The next page shows what can be brought over.",
         "extinction": "This is the Extinction menu from Ghosts.", "operators": "Press Pick on who you want to be.", "armory": "Press Pick on the gun you want.",
         "quiet_line": "This is The Quiet Line, our own campaign. BO7 cannot play it yet.", "ghosts_campaign": "Starts your own Call of Duty: Ghosts. Tick off what you have done.",
         "l4d": "Starts your own Left 4 Dead. Tick off the campaigns you have finished.", "toontown": "Pick a place, then press BO7 4x Export. See Before / After shows what changed.",
         "battlefront2_2005": "Pick a Battlefront II (2005) map, 4x PBR settings, and 3D LUTs for BO7.", "battlefront3_2008": "Scan Battlefront III (2008) DATA, pick planets, 4x PBR settings, and 3D LUTs.",
         "lego_star_wars": "Pick a LEGO Star Wars episode, minifig rigs, and 4x ABS plastic PBR settings.", "halo_mcc": "Pick a Halo MCC game, Firefight rules, and 4x Mjolnir PBR settings.",
         "ghosts2": "The plan of Ghosts 2: 18 missions and 4 maps. None is built yet.",
         "ghosts_extinction_bo7": "Pick an Extinction map and its 4x picture settings.", "stock_zone_tools": "Type a name, pick a template, press One Click.",
         "mymaps": "These are your maps. You start them inside BO7.", "blackwingai": "Type a question and press Ask.", "help": "Short answers in plain words."}


# ---------------------------------------------------------------- plain data (no window parts): what Home says ---------
def plural(n, one, many=None):
    return "%d %s" % (n, one if n == 1 else (many or one + "s"))


def two_lines(text, measure, room):
    """the words of text on at most two lines of `room` pixels (measure(text) -> pixels); what does not fit ends in dots"""
    lines, cut = [""], False
    for w in str(text).split():
        t = (lines[-1] + " " + w).strip()
        if measure(t) <= room or not lines[-1]:
            lines[-1] = t
        elif len(lines) < 2:
            lines.append(w)
        else:
            cut = True
            break
    if cut:
        while lines[-1] and measure(lines[-1] + " ...") > room:
            lines[-1] = lines[-1].rsplit(" ", 1)[0] if " " in lines[-1] else ""
        lines[-1] = (lines[-1] + " ...").strip()
    return "\n".join(lines)


def view_items(simple, own, extra=()):
    """the side bar: [(key, label)]. own = the launcher's own pages in its own order, extra = more pages for the full view"""
    if simple:
        return list(SIMPLE)
    return [("home", "Home")] + list(own) + list(extra) + [("help", "Help")]


def steps(s):
    """s = the state as plain values (see Easy.state) -> the sections of the Home page.
    Every card: key, step (its number or 0), state ("done" | "next" | "wait"), name, sub, buttons."""
    who, gun = s.get("op"), s.get("gun")                              # picked in the launcher: (id, name) / (key, name) or None
    g_who, g_gun = s.get("game_op"), s.get("game_gun")                # what BO7 has saved now, the same shapes, or None
    known, open_ = s.get("game_known", True), bool(s.get("game_open"))
    same_who = who is None or (g_who is not None and who[0] == g_who[0])
    same_gun = gun is None or (g_gun is not None and gun[0] == g_gun[0])
    picked = who is not None or gun is not None
    sent = picked and same_who and same_gun and known

    has = g_who is not None or g_gun is not None                      # BO7 has something saved from before

    def now(pick, game, nothing, lists_ready):
        if pick and (game is None or pick[0] != game[0]):
            return "You picked %s. Step 4 puts it into the game." % pick[1]
        if pick or game:
            return "In your game now: %s." % (pick or game)[1]
        return nothing if lists_ready else "Looking into your game ..."      # c1bc6beb 12-27: the lists come some seconds after the window

    cards = [
        {"key": "who", "step": 1, "name": "Who do you want to be?", "state": "done" if (who or g_who) else "wait",
         "sub": now(who, g_who, "Nobody picked yet. BO7 uses its own soldier.", s.get("ops_ready", True)),
         "buttons": [{"id": "go", "text": "Choose", "kind": "soft", "tip": "Opens the list of characters. Press Pick on the one you want."}]},
        {"key": "gun", "step": 2, "name": "Which gun do you want?", "state": "done" if (gun or g_gun) else "wait",
         "sub": now(gun, g_gun, "No special gun picked. You still get BO7's normal guns.", s.get("guns_ready", True)),
         "buttons": [{"id": "go", "text": "Choose", "kind": "soft", "tip": "Opens the list of guns. Press Pick on the one you want."}]},
    ]
    n_in, n_ready = s.get("maps_in"), int(s.get("maps_ready") or 0)
    if n_in is None:
        maps = "The list of maps could not be read. Press Look, then Look again." if s.get("maps_problem") else "Looking at your maps ..."
    else:
        own = int(s.get("maps_own") or 0)
        maps = ("%s in your game%s. You choose the map inside BO7." % (plural(n_in, "extra map is", "extra maps are"), ", %d with %s own level" % (own, "its" if own == 1 else "their") if own else "") if n_in else
                "No extra map is in your game yet. BO7 still has its own maps.")
        if n_ready:
            maps += " %s finished and can be put in." % plural(n_ready, "more is", "more are")
    cards.append({"key": "maps", "step": 3, "name": "Your maps", "state": "done" if n_in else "wait", "sub": maps,
                  "buttons": [{"id": "go", "text": "Look", "kind": "soft", "tip": "Shows the maps that are in your game and the finished ones."}]})

    names = " and ".join(p[1] for p in (who, gun) if p)
    if not picked:
        send = {"state": "wait", "sub": "Pick a character or a gun first (steps 1 and 2).", "on": False}
    elif sent:
        send = {"state": "done", "sub": "Done. Your game has %s. Press Start BO7." % names, "on": True, "text": "Send again", "kind": "soft"}
    else:
        send = {"state": "next", "on": True,
                "sub": ("BO7 is open. Close it first, then press Send to BO7." if open_ else
                        "%s %s into BO7. It shows you first what it sends. BO7 must be closed." % (names, "goes" if not (who and gun) else "go"))}
    cards.append({"key": "send", "step": 4, "name": "Put your picks into the game", "state": send["state"], "sub": send["sub"],
                  "buttons": [{"id": "go", "text": send.get("text", "Send to BO7"), "kind": send.get("kind", "primary"), "on": send["on"],
                               "tip": "Writes your character and your gun into BO7's saved picks. The game uses them at its next start. Undo last Send takes it back."}]})
    if open_:
        play = {"sub": "BO7 is open already. Have fun!", "on": False, "state": "done"}
    elif picked and not sent:
        play = {"sub": "Opens Black Ops 7. Tip: press Send to BO7 first, or you play with your old picks.", "on": True, "state": "wait"}
    else:
        play = {"sub": "Opens Black Ops 7. It asks you first.", "on": True, "state": "next" if sent or not picked else "wait"}
    cards.append({"key": "play", "step": 5, "name": "Play!", "state": play["state"], "sub": play["sub"],
                  "buttons": [{"id": "go", "text": "Start BO7", "kind": "go", "on": play["on"], "tip": "Opens the Kronos launcher, which starts Black Ops 7."}]})

    # gold = the ONE thing to do next: what is still missing (first who, then the gun), then Send, then Play. Somebody who comes back
    # and has picks in the game already goes straight to Play.
    first = None if sent or (has and not picked) else next((c for c in cards if c["key"] in ("who", "gun") and c["state"] == "wait"), None)
    if first is not None:
        for c in cards:
            if c["state"] == "next":
                c["state"] = "wait"
        first["state"] = "next"
    for c in cards:
        b = c["buttons"][0]
        if c["key"] in ("who", "gun"):
            b["kind"] = "primary" if c["state"] == "next" else "soft"
        elif c["key"] == "send" and b.get("on", True) and c["state"] != "next":
            b["kind"] = "soft"                                          # it works, but another step comes first

    more = []
    n_up = int(s.get("updates") or 0)
    if n_up or n_ready:
        what = " and ".join(x for x in (plural(n_up, "finished update") if n_up else "", plural(n_ready, "finished map") if n_ready else "") if x)
        more.append({"key": "new", "step": 0, "state": "wait", "name": "New things are ready", "pill": ("NEW", "good"),
                     "sub": "%s %s for your yes. Nothing goes into BO7 by itself." % (what, "waits" if n_up + n_ready == 1 else "wait"),
                     "buttons": [{"id": "go", "text": "Look at them", "kind": "soft", "tip": "Opens the window that puts finished things into BO7. It asks before anything changes."}]})
    if s.get("can_undo"):
        more.append({"key": "undo", "step": 0, "state": "wait", "name": "Oops, take it back", "sub": "Brings back the picks BO7 had before your last Send.",
                     "buttons": [{"id": "go", "text": "Undo last Send", "kind": "neutral"}]})
    ai = s.get("ai") or {}
    if ai.get("ready"):
        ai_mid = ai.get("id") or "Blackwing-1"
        ai_sc = ai.get("score")
        ai_pill = ("%d/300 READY" % ai_sc, "good") if isinstance(ai_sc, int) and ai_sc > 0 else ("READY", "good")
        more.append({"key": "ai", "step": 0, "state": "wait", "name": "Talk to Blackwing-1 (Your AI)", "pill": ai_pill,
                     "sub": "Model %s runs locally on GPU or CPU. Ask about maps, perks, guns, or run /doctor." % ai_mid,
                     "buttons": [{"id": "go", "text": "Open Blackwing AI", "kind": "soft", "tip": "Opens Blackwing-1 right inside Blackwing Station."}]})
    more.append({"key": "games", "step": 0, "state": "wait", "name": "Bring a whole game into BO7", "sub": "Ghosts, Halo, Black Ops and more. Pick a game and press one button.",
                 "buttons": [{"id": "go", "text": "Show games", "kind": "soft", "tip": "Shows the games, their modes and maps, and how far each one is."}]})
    more.append({"key": "report", "step": 0, "state": "wait", "name": "Something went wrong in the match?",
                 "sub": "Write what you saw. It is saved on this PC with what BO7 wrote down, so it can be repaired.",
                 "buttons": [{"id": "go", "text": "Tell what happened", "kind": "neutral", "tip": "Opens a small window for your words. Nothing is sent anywhere."}]})
    more.append({"key": "tools", "step": 0, "state": "wait", "name": "Find a tool", "sub": "Search, pin favorites or check for missing and broken files.",
                 "buttons": [{"id": "go", "text": "Open Tools", "kind": "soft"}]})
    more.append({"key": "help", "step": 0, "state": "wait", "name": "How does this work?", "sub": "Short answers in plain words.",
                 "buttons": [{"id": "go", "text": "Open Help", "kind": "neutral"}]})
    if s.get("simple", True):
        more.append({"key": "all", "step": 0, "state": "wait", "name": "More tools (for builders)",
                     "sub": "Classes, light and textures, tools, settings and checks. You do not need them to play.",
                     "buttons": [{"id": "go", "text": SHOW_ALL, "kind": "neutral"}]})
    else:
        more.append({"key": "all", "step": 0, "state": "wait", "name": "Too many pages?", "sub": "The simple view shows only what you need to play.",
                     "buttons": [{"id": "go", "text": SHOW_SIMPLE, "kind": "neutral"}]})
    return [{"title": "", "note": "", "cards": cards}, {"title": "More", "note": "", "cards": more}]


def gold(sections):
    """the key of the step that is gold now, None when there is none"""
    return next((c["key"] for s in sections for c in s["cards"] if c.get("step") and c.get("state") == "next"), None)


LACKS = {"no hands": "its hands", "no sound": "its sound", "no fx": "its light and smoke", "no effects": "its light and smoke"}


def plain_guns(sections):
    """the Armory's own cards in plain words: what can be picked first, the grey ones together at the end. The cards keep their keys and buttons"""
    out, later = [], []
    for s in sections:
        ready = []
        for c in s["cards"]:
            if c.get("lit"):
                lack = [LACKS.get(w, w[3:]) for w in (x.strip() for x in str(c.get("sub", "")).split("\u00b7")) if w.startswith("no ")]
                ready.append(dict(c, sub="Works, but %s %s missing." % (" and ".join(lack), "is" if len(lack) == 1 else "are") if lack else "You can use this gun.",
                                  pill=("READY", "warn" if lack else "good")))
            else:
                later.append(dict(c, sub="Not in your game yet.", pill=("NOT YET", "dim"), buttons=[dict(b, text="Not yet") for b in c.get("buttons") or []]))
        if ready:
            out.append(dict(s, cards=ready, note="%d" % len(ready)))
    return out + ([{"title": "Not in your game yet", "note": "%d" % len(later), "cards": later}] if later else [])


def plain_people(sections, group_of=None, want="", before=()):
    """the Operators page's own cards in plain words. group_of(card key) -> its group; want = only this one ("" = all); before = the keys picked last, newest first"""
    def card(c):
        pill, kind = (tuple(c.get("pill") or ("", "")) + ("", ""))[:2]
        if pill == "NOT KNOWN":                                         # 12-27: said READY before anybody had looked
            wait = "reading" in str(c.get("sub", ""))
            return dict(c, sub="Looking into your game ..." if wait else "Your game could not be read, so nobody knows if the body is the right one.", pill=("ONE MOMENT" if wait else "NOT KNOWN", "dim"))
        if pill == "NOT IN BO7":
            return dict(c, sub="Not in your game yet.", pill=("NOT YET", "dim"), buttons=[dict(b, text="Not yet") for b in c.get("buttons") or []])
        if pill == "BO7 BODY":
            return dict(c, sub="Only the name and the picture. The body is a normal BO7 soldier.", pill=("NAME ONLY", "warn"))
        if kind == "warn":
            return dict(c, sub="You can pick this one, but a check found a fault in the body. It may look odd.", pill=("MAY LOOK ODD", "warn"))
        return dict(c, sub="You can play as this one." + (" The body was not checked yet." if "not checked" in str(c.get("sub", "")) else ""), pill=("READY", "good"))
    out = [dict(s, title="Found" if s.get("title") == "Found" else "Pick one", note="%d" % len(s["cards"]), cards=[card(c) for c in s["cards"]]) for s in sections]
    if group_of is None or len(out) != 1 or out[0]["title"] == "Found":  # a search goes through everybody, whatever group is chosen
        return out
    cards = {c["key"]: c for c in out[0]["cards"]}
    if want:
        some = [c for c in cards.values() if group_of(c["key"]) == want]
        return [{"title": want, "note": "%d" % len(some), "cards": some}]
    first, rest = [cards.pop(k) for k in before if k in cards], {}
    for c in cards.values():
        rest.setdefault(group_of(c["key"]), []).append(c)
    top = [{"title": "You picked before", "note": "", "cards": first}] if first else []
    return top + [{"title": g, "note": "%d" % len(rest[g]), "cards": rest[g]} for g in sorted(rest, key=lambda g: G.GROUPS.index(g) if g in G.GROUPS else 99)]


def simple_maps(cards):
    """cards = the launcher's own map cards (map_cards) -> the sections of the simple Maps page: in the game, finished, and
    one row that says how many are not ready. The buttons carry the launcher's own button ids, so a press does the same thing."""
    inside, ready, rest = [], [], 0
    for c in cards:
        w = c.get("word")
        if w in IN_GAME:
            half = "own level is switched off" in str(c.get("sub"))      # it can be started, but as a stand-in on top of a BO7 map (12-27: looked the same as the real one)
            inside.append({"key": c["key"], "step": 0, "state": "done", "name": c["name"].replace("  ", " "), "pill": ("ON A BO7 MAP", "warn") if half else ("IN YOUR GAME", "good"),
                           "sub": "It plays on top of a BO7 map now. Use the real map switches its own level on." if half else "Choose it inside BO7, in the game's own map menu.",
                           "buttons": [{"id": "swap", "text": "Use the real map", "kind": "soft", "tip": "Opens Pick 2 Maps. BO7 holds two of your own maps at a time."}] if half else []})
        elif w == "ready":
            ready.append({"key": c["key"], "step": 0, "state": "next", "name": c["name"].replace("  ", " "), "pill": ("FINISHED", "info"),
                          "sub": "Not in your game yet. A window opens that asks you first. BO7 must be closed.",
                          "buttons": [{"id": "send", "text": "Put into BO7", "kind": "primary", "tip": "Opens a black window that checks every file, makes a backup and asks you before it goes in."}]})
        elif w == "off":
            swap = any(b.get("id") == "open" and b.get("on", True) for b in c.get("buttons") or [])
            inside.append({"key": c["key"], "step": 0, "state": "wait", "name": c["name"].replace("  ", " "), "pill": ("SWITCHED OFF", "warn"),
                           "sub": "On your PC, but switched off. Press Use this map to bring it in." if swap else c.get("sub") or "In the game folder, but switched off.",
                           "buttons": [{"id": "swap", "text": "Use this map", "kind": "primary", "tip": "Opens Pick 2 Maps. BO7 holds two of your own maps at a time."} if b["id"] == "open" else b
                                       for b in c.get("buttons") or [] if b.get("id") in ("open", "send") and b.get("on", True)][:1]})
        else:
            rest += 1
    out = []
    if inside:
        out.append({"title": "In your game", "note": plural(sum(c["state"] == "done" for c in inside), "map"), "cards": inside})
    if ready:
        out.append({"title": "Finished, you can put them in", "note": plural(len(ready), "map"), "cards": ready})
    if rest:
        out.append({"title": "Not ready yet", "note": "", "cards": [
            {"key": "rest", "step": 0, "state": "wait", "name": "%s not ready yet" % plural(rest, "more map is", "more maps are"),
             "sub": "They still have to be made for BO7. That is builder work and can take hours.",
             "buttons": [{"id": "all", "text": "Show all maps", "kind": "neutral", "tip": "Opens the full Maps & Modes page with every map and its state."}]}]})
    return out


HELP = (
    ("What does this program do?",
     "It gets your Black Ops 7 ready: who you are, which gun you hold and which maps are in the game. Then it starts the game."),
    ("What do I do first?",
     "Go to Home and do the steps from top to bottom: choose who you are, choose a gun, press Send to BO7, then Start BO7. The gold step is always the next one."),
    ("What is Send to BO7?",
     "It writes your character and one gun into BO7's saved picks. The game uses them the next time it starts. It shows you first what it will send, and BO7 must be closed."),
    ("Why can I not pick some guns or characters?",
     "The grey ones are not in the game yet. A builder can put them in with the Weapon Tool or the Character Studio. Open Tools."),
    ("Can I bring a whole game into BO7?",
     "Open Games, pick a game and press Start. It copies the maps and guns, changes them for BO7 and tests them. That takes hours. When something is finished, you decide if it goes in."),
    ("Is it then the same game?",
     "The maps and guns look like the original. BO7 still runs the game, so the enemies move like BO7's own. Team matches and story missions do not work yet, and the Games page says so."),
    ("What is Blackwing AI?",
     "It is your own AI, trained on this PC. Ask it about maps, perks, guns, characters and keys. It answers from your files. If it does not know something, it says so."),
    ("How do I choose a map?",
     "Maps that are in your game are chosen inside BO7, in the game's own map menu. The Maps page here shows which ones are in."),
    ("A map says FINISHED. What now?",
     "Press Put into BO7 on that map. A black window opens, checks the files, makes a backup and asks you. Close BO7 before you do it."),
    ("I pressed the wrong thing. Can I go back?",
     "Yes. Undo last Send on Home brings back the picks from before. To take out a map or an update, open Tools: One-Click Map takes a map out, Put Into BO7 takes an update out."),
    ("Something in the match was wrong. What do I do?",
     "Go to Home and press Tell what happened. Write what you saw. The launcher saves it on this PC with BO7's own notes about that match, so Claude can find the fault."),
    ("A gold button says Use the new launcher. Is that OK?",
     "Yes. A newer version of this program is ready on your PC. Press it: this window closes and the new one opens. The old one is kept."),
    ("Why must BO7 be closed?",
     "The game reads its files when it starts. Changing them while it runs can break a match, so the launcher says no until the game is closed."),
    ("Does it change Call of Duty itself?",
     "No. The game's own files are left alone. Your picks and maps go into the mod folder, and the old files are kept as a backup first."),
    ("Where are all the other buttons?",
     "Press Show all pages at the bottom of the side bar or on Home. Those pages are for building maps, guns and tools. You do not need them to play."),
)


# ---------------------------------------------------------------- window parts ------------------------------------------
class BigList(U.CardList):
    """rows like CardList, only larger and easier to read: a number in a ring (gold = next, green tick = done), a 16 pt name,
    an 11 pt line that may run over two lines, and buttons 42 pixels high. Cards also take "step" and "state"."""
    BTN_H, BTN_FONT, RING = 42, 12, 50

    def __init__(self, parent, title, sub, on_action, right=None, card_h=104, fit=0):
        self.pic = None                                                  # (width, height) = the rows have a picture on the left (the card's "image")
        self.fit, self.most_h = fit, card_h                              # fit = so many cards always stand in the window at once (they get lower in a low window)
        super().__init__(parent, title, sub, on_action, right=right, card_h=card_h)

    def _bw_draw(self):
        if self.fit:
            self.card_h = max(64, min(self.most_h, (self.cv.winfo_height() - 4) // self.fit - 8))
        super()._bw_draw()

    def _bt(self, text, kind, hot, on=True, w=None, h=None):
        L = self.look
        w = w or max(118, L.font(self.BTN_FONT, semi=True).measure(text) + 44)
        i = 3 if not on else 1 if hot else 0
        a, b = U.KINDS[kind][i]
        gold = kind == "primary" and on
        return L.box(w, h or self.BTN_H, 10, a, None if gold else b, b if gold else None), w, U.KINDS[kind][4 if on else 5]

    def _button(self, key, b, x, y, w=None, h=None):
        c, on, h = self.cv, b.get("on", True), h or self.BTN_H
        im, w, fg = self._bt(b["text"], b.get("kind", "neutral"), False, on, w, h)
        bt = "b:%s:%s" % (key, b["id"])
        c.create_image(x, y, anchor="nw", image=im, tags=("btn", bt, "bi:" + bt, "k:" + key))
        c.create_text(x + w / 2, y + h // 2, text=b["text"], fill=fg, font=self.look.font(self.BTN_FONT, semi=True), tags=("btn", bt, "k:" + key))
        self.btn[bt] = (key, b, w, h)
        return w

    def _pill(self, text, kind, x, y, tag, anchor="ne"):
        c, f = self.cv, self.look.font(10, semi=True)
        w = f.measure(text) + 24
        bg, fg = U.PILLS[kind]
        x0 = x - w if anchor == "ne" else x
        c.create_image(x0, y - 2, anchor="nw", image=self.look.box(w, 26, 7, bg, U.mix(bg, fg, .35)), tags=tag)
        c.create_text(x0 + w / 2, y + 11, text=text, fill=fg, font=f, tags=tag)
        return w

    def _draw_row(self, k, y, W):
        c, L, h, key = self.cv, self.look, self.card_h, k["key"]
        x0, x1 = 26, W - 22
        tag = ("card", "k:" + key)
        self.pos[key], self.spot[key] = (y, y + h), (k, self._draw_row, (y, W))
        state = k.get("state")
        c.create_image(x0, y, anchor="nw", tags=tag + ("bg:" + key,), image=self._plate(False, k.get("picked") or state == "next" and bool(k.get("step"))))
        tx = x0 + 24
        if k.get("step"):
            cx, cy, d = x0 + 50, y + h // 2, min(self.RING, h - 14)
            if state == "done":
                c.create_image(cx, cy, image=L.ball(d, "#0b2c1d", U.GOOD, 2.0), tags=tag)
                c.create_text(cx, cy, text="\u2713", fill=U.GOOD, font=L.font(20, bold=True), tags=tag)
            elif state == "next":
                c.create_image(cx, cy, image=L.ball(d, U.GOLD), tags=tag)
                c.create_text(cx, cy, text=str(k["step"]), fill="#1a1202", font=L.font(20, semi=True), tags=tag)
            else:
                c.create_image(cx, cy, image=L.ball(d, U.CARD_HI, U.BTN_LINE, 1.6), tags=tag)
                c.create_text(cx, cy, text=str(k["step"]), fill=U.FG, font=L.font(20, semi=True), tags=tag)
            tx = x0 + 96
        if self.pic:
            c.create_image(x0 + 8 + self.pic[0] // 2, y + h // 2, image=k.get("image") or "", tags=tag + ("pic:" + key,))
            tx = x0 + self.pic[0] + 26
        bx = x1 - 16
        for b in reversed(k.get("buttons") or []):
            w = max(118, L.font(self.BTN_FONT, semi=True).measure(b["text"]) + 44)
            self._button(key, b, bx - w, y + h // 2 - self.BTN_H // 2, w)
            bx -= w + 10
        if k.get("pill"):
            bx -= self._pill(k["pill"][0], k["pill"][1], bx - 4, y + h // 2 - 11, tag) + 14
        room = max(140, bx - tx - 12)
        nf, sf = L.font(16, semi=True), L.font(11)
        sub = two_lines(k.get("sub", ""), sf.measure, room) if h >= 84 else U.fit(k.get("sub", ""), sf, room)
        top = y + h // 2 - (33 if "\n" in sub else 24)
        c.create_text(tx, top, anchor="nw", text=U.fit(k["name"], nf, room), fill="#ffffff", font=nf, tags=tag)
        c.create_text(tx, top + 31, anchor="nw", text=sub, fill="#b4c8dc", font=sf, tags=tag)

    def _plate(self, hot, picked=False):
        return self.look.box(self.row_w, self.card_h, 14, "#0d1828" if hot else U.CARD, U.GOLD if picked else U.HOLO if hot else U.CARD_LINE,
                             lw=1.8 if picked else 1.0, alpha=.92)

    def _light(self, key, on):
        k = self.spot[key][0] if key in self.spot else {}
        self.cv.itemconfigure("bg:" + key, image=self._plate(on, k.get("picked") or k.get("state") == "next" and bool(k.get("step"))))


class Easy:
    """the add-on on one launcher window. app = the Launcher object."""

    def __init__(self, app):
        self.app, self.shell = app, app.shell
        self.launcher = sys.modules.get(type(app).__module__)            # blackwing_launcher itself (its map words live there)
        self.own = list(self.shell.labels.items())                      # the launcher's own pages, in its own order
        self.extra, self.shown, self.last, self.last_maps, self.heads_own, self.sections = [], set(), None, None, {}, []
        self.home = self.maps = None
        self.simple = app.data.config.get("simple_view", True) is not False

    # ---- start
    def attach(self):
        app, shell = self.app, self.shell
        own_say = app.say

        def say(text, kind="dim"):
            """the launcher's own words name pages the simple view does not have"""
            for a, b in PLAIN_WORDS if self.simple else ():
                text = str(text).replace(a, b)
            own_say(text, kind)
        app.say = say
        self.add_page("home", "Home", self.home_page, full=False)
        self.add_page("mymaps", "Maps", self.maps_page, full=False)
        self.add_page("help", "Help", self.help_page, full=False)
        self.add_page("bringgames", "Games into BO7", self.games_page)
        self.add_page("blackwingai", "Blackwing AI", self.ai_page)
        if hasattr(app, "extinction_page"):
            self.add_page("extinction", "Extinction", app.extinction_page)      # the standalone Ghosts Extinction menu
        if hasattr(app, "quiet_line_page"):
            self.add_page("quiet_line", "Campaign", app.quiet_line_page)       # The Quiet Line, a screen of its own
        if hasattr(app, "ghosts_campaign_page"):
            self.add_page("ghosts_campaign", "Ghosts Campaign", app.ghosts_campaign_page)      # starts his own copy, and a checklist
        if hasattr(app, "l4d_page"):
            self.add_page("l4d", "Left 4 Dead 1 & 2", app.l4d_page)                    # starts his own copies; modes/l4d
        if hasattr(app, "toontown_page"):
            self.add_page("toontown", "Toontown (BO7 4x)", app.toontown_page)          # larger pictures and BO7's light, files only; modes/toontown
        if hasattr(app, "battlefront2_2005_page"):
            self.add_page("battlefront2_2005", "Battlefront II (BO7 4x)", app.battlefront2_2005_page)   # modes/battlefront2_2005
        if hasattr(app, "battlefront3_2008_page"):
            self.add_page("battlefront3_2008", "Battlefront III (BO7 4x)", app.battlefront3_2008_page)  # modes/battlefront3_2008
        if hasattr(app, "lego_star_wars_page"):
            self.add_page("lego_star_wars", "LEGO Star Wars (BO7 4x)", app.lego_star_wars_page)         # modes/lego_star_wars
        if hasattr(app, "halo_mcc_page"):
            self.add_page("halo_mcc", "Halo MCC (BO7 4x)", app.halo_mcc_page)                           # modes/halo_mcc
        if hasattr(app, "ghosts2_page"):
            self.add_page("ghosts2", "Ghosts 2", app.ghosts2_page)                                      # modes/ghosts2
        if hasattr(app, "ghosts_extinction_bo7_page"):
            self.add_page("ghosts_extinction_bo7", "Extinction (BO7 4x)", app.ghosts_extinction_bo7_page)      # modes/ghosts_extinction_bo7
        if hasattr(app, "stock_zone_tools_page"):
            self.add_page("stock_zone_tools", "Stock Zone Tools", app.stock_zone_tools_page)            # new maps of his own; modes/stock_zone_tools
        try:
            import bw_light_texture_panel as panel                      # the Lighting & Textures page: only in the full view
            self.add_page("lighttex", "Lighting & Textures", lambda parent: panel.page(parent, app))
        except Exception:                                               # noqa: BLE001 - the launcher works without that page
            pass
        self.wrap("summary", self.refresh)
        self.wrap("waiting_done", self.refresh)
        self.wrap("fill_maps", self.refresh_maps)
        self.wrap_pick("pick_op", "op")
        self.wrap_pick("pick_gun", "gun")
        self.watch = report.Watch(app.data.path("kronos"), self.base())
        self.new_button = None
        old = shell.on_show
        shell.on_show = lambda key: ((old(key) if old else None), self.page_shown(key))[1]
        shell.bar.add_action(SHOW_ALL if self.simple else SHOW_SIMPLE, self.toggle)
        self.kept = self.bar_parts()
        self.apply()
        shell.show("home")
        self.tick()
        shell.after(2500, self.ai_wake)
        shell.bind("<Destroy>", self.ai_end, add="+")
        app.say(HINTS["home"])
        self.hint = HINTS["home"]
        shell.after(4000, self.look_newer)
        return self

    def add_page(self, key, label, build, full=True):
        """a page more; full = it also stands in the side bar of the full view (between the launcher's pages and Help)"""
        self.shell.pages[key], self.shell.labels[key] = build, label
        if full:
            self.extra.append((key, label))

    def wrap(self, name, after):
        """after() runs every time the launcher's own method `name` has run"""
        old = getattr(self.app, name)

        def both(*a, **k):
            r = old(*a, **k)
            try:
                after()
            except Exception:                                           # noqa: BLE001 - the easy pages never stop the launcher
                pass
            return r
        setattr(self.app, name, both)

    def wrap_pick(self, name, what):
        """after a pick the line at the bottom says what comes next (only in the simple view)"""
        old = getattr(self.app, name)

        def both(*a, **k):
            before = getattr(self.app, what)
            r = old(*a, **k)
            now = getattr(self.app, what)
            if self.simple and now is not None and now is not before:
                try:
                    if what == "op":
                        self.remember_person()
                    s = self.state()
                    pick = s["op"] if what == "op" else s["gun"]
                    there = s["game_op"] if what == "op" else s["game_gun"]
                    if there is not None and pick is not None and there[0] == pick[0]:
                        self.app.say("%s is in your game already." % pick[1], "good")
                    elif pick is not None:
                        lack = "a gun (Guns, on the left)" if not (s["gun"] or s["game_gun"]) else "who you want to be (Characters, on the left)" if not (s["op"] or s["game_op"]) else ""
                        self.app.say("You picked %s. Next: %spress Send to BO7." % (pick[1], "choose %s, or " % lack if lack else ""), "good")
                except Exception:                                       # noqa: BLE001 - the pick itself is done, only the hint is missing
                    pass
            return r
        setattr(self.app, name, both)

    def tick(self):
        """every few seconds while Home is open: BO7 was opened or closed, or its saved picks changed"""
        try:
            if not self.shell.winfo_exists():
                return
            open_ = bool(U.bo7_running())
            if self.watch.was and not open_:
                threading.Thread(target=self.watch.look, args=(open_,), daemon=True).start()       # copies files: not in the window's own time
            else:
                self.watch.look(open_)
            if self.shell.key == "home":
                self.refresh()
            self.shell.after(4000, self.tick)
        except tk.TclError:
            pass

    # ---- a newer launcher, and what went wrong in the last match
    def look_newer(self):
        """now and then: is there a newer launcher in the project folder? Then a gold button stands at the top right, on every page"""
        def work():
            try:
                found.append(own_file.newer(self.base()))
            except Exception:                                           # noqa: BLE001 - then there is just no button
                found.append(None)

        def look():
            try:
                if not found:
                    self.shell.after(300, look)
                    return
                if found[0] and self.new_button is None:
                    self.new_file = found[0]
                    top = getattr(getattr(self.app, "updates", None), "master", None)
                    if top is not None:
                        self.new_button = U.Button(top, text="Use the new launcher", kind="primary", command=self.use_newer)
                        self.new_button.pack(side="right", padx=8, pady=4)
                        self.app.say("A newer launcher is ready. Press Use the new launcher at the top right.", "good")
                if self.new_button is None:
                    self.shell.after(60000, self.look_newer)
            except tk.TclError:
                pass
        found = []
        threading.Thread(target=work, daemon=True).start()
        look()

    def use_newer(self):
        from tkinter import messagebox
        busy = [t.name for t in getattr(self.app, "running", {}).values() if t.alive()]
        if busy:
            self.app.say("Wait until %s is done, then press it again." % " and ".join(busy), "warn")
            return
        if not messagebox.askokcancel("New launcher", "This window closes and the new launcher opens. That takes some seconds.\n\nYour old launcher is kept as a backup.", parent=self.app.root):
            return
        self.new_button.state(["disabled"])
        self.app.say("The new launcher is opening ...", "good")
        self.shell.update_idletasks()
        try:
            own_file.use_new(self.base(), self.new_file)
        except OSError as exc:
            self.new_button.state(["!disabled"])
            self.app.say("The new launcher did not open: %s" % exc, "bad")
            return                                                      # the new one asks this window to close when it is up (one_window)

    def save_report(self):
        """what BO7 wrote about the last match, with his own words, in one folder"""
        from tkinter import simpledialog
        note = simpledialog.askstring("What went wrong?", "Write in your own words what went wrong in the match.\nIt is saved on this PC together with what BO7 wrote down.", parent=self.app.root)
        if note is None:
            return
        try:
            d = report.keep(self.app.data.path("kronos"), self.base(), note.strip())
        except OSError as exc:
            self.app.say("It could not be saved: %s" % exc, "bad")
            return
        self.app.say("Saved. Now tell Claude: look at my last match report." if d else "There is nothing to save yet. Play a match first.", "good" if d else "warn")

    # ---- simple view / all pages
    def items(self):
        items = view_items(self.simple, self.own, self.extra)
        have = {k for k, _l in items}
        return items + [(k, self.shell.labels[k]) for k in sorted(self.shown - have) if k in self.shell.labels]

    def bar_parts(self):
        """the parts only a builder needs: Check files and Undo Send in the bar at the bottom, Latest Log and Releases at the top"""
        found = []
        for frame, before in ((getattr(self.app, "bar", None), getattr(self.app, "picked", None)),
                              (getattr(getattr(self.app, "updates", None), "master", None), None)):
            if frame is None:
                continue
            kids = frame.pack_slaves()
            for w in kids:
                try:
                    text = str(w.cget("text"))
                except tk.TclError:
                    continue
                if text in ("Check files", "Undo Send", "Latest Log", "Releases"):
                    info = {k: v for k, v in w.pack_info().items() if k in ("side", "padx", "pady", "fill", "expand")}
                    found.append((w, info, before or next((x for x in reversed(kids) if x.pack_info().get("side") == "left"), None)))
        return found

    def apply(self):
        self.shell.bar.set_items(self.items())
        self.shell.bar.actions[:] = [(SHOW_ALL if self.simple else SHOW_SIMPLE, self.toggle)]
        self.shell.bar.select(self.shell.key)
        for w, info, before in self.kept:
            try:
                if self.simple:
                    w.pack_forget()
                elif not w.winfo_manager():
                    w.pack(**info, **({"before": before} if before is not None and before.winfo_manager() else {}))
            except tk.TclError:
                pass
        self.heads()
        self.refresh(force=True)
        self.bar_look()

    def bar_look(self):
        """the two buttons at the bottom right. Simple view: Send is gold only when it is the next step, and on Home both are away, because
        Home has them as steps 4 and 5 (the same button twice, and two gold ones, only confuse)."""
        send, play, before = (getattr(self.app, n, None) for n in ("game_send_button", "play_button", "picked"))
        if send is None or play is None or before is None:
            return
        try:
            kind = "primary" if not self.simple or gold(self.sections) == "send" else "soft"
            if getattr(send, "_bw_kind", kind) != kind:
                send._bw_kind = kind
                send._bw_restyle()
            if self.simple and self.shell.key == "home":
                send.pack_forget()
                play.pack_forget()
            elif not send.winfo_manager():
                kids = [w for w in getattr(self.app, "bar").pack_slaves()]
                play.pack(side="right", padx=(8, 22), pady=10, before=kids[0])
                send.pack(side="right", pady=10, after=play)
        except tk.TclError:
            pass

    def toggle(self):
        self.simple = not self.simple
        if self.simple:                                                 # the two boxes that filter are away in the simple view: nothing may stay filtered
            for var, word in ((getattr(self.app, "op_show", None), "Own body"), (getattr(self.app, "gun_show", None), "All guns")):
                if var is not None:
                    var.set(word)
        self.shown.clear()
        self.app.data.config["simple_view"] = self.simple
        self.app.keep()
        self.apply()
        if self.simple and self.shell.key not in dict(SIMPLE):
            self.shell.show("home")
        self.app.say("Simple view: only the pages you need to play." if self.simple else "All pages are shown. Simple view (bottom left) hides the builder pages again.", "info")

    def page_shown(self, key):
        """a page that is not in the side bar was opened (a button led there): it gets its place, so there is a way back"""
        if key not in {k for k, _l in self.items()}:
            self.shown.add(key)
            self.shell.bar.set_items(self.items())
            self.shell.bar.select(key)
        if key == "home":
            self.refresh(force=True)
        elif key == "mymaps":
            self.refresh_maps(force=True)
        if self.simple and getattr(self.app, "said", "") == getattr(self, "hint", None) and key in HINTS:      # only our own line is changed, never news
            self.hint = HINTS[key]
            self.app.say(self.hint)
        self.heads()
        self.bar_look()

    HEADS = {"armory": ("rack", "Guns", "Press Pick on the gun you want. The ones at the end are not in your game yet.", plain_guns, "No gun fits that word.", "gun_show", "fill_guns", "Search a gun"),
             "operators": ("ops", "Characters", "Press Pick on who you want to be. Search finds a name fast.", plain_people, "Nobody fits that word.", "op_show", "fill_ops", "Search a name")}

    def heads(self):
        """the two picking pages: Guns and Characters in plain words in the simple view, the launcher's own words in the full view"""
        for key, (attr, title, sub, plain, empty, show, fill, hint) in self.HEADS.items():
            page = getattr(self.app, attr, None)
            head = getattr(page, "head", None)
            if head is None:
                continue
            if key not in self.heads_own:
                self.heads_own[key] = (head.t, head.s)
                self.plain_page(page, self.people if key == "operators" else plain, empty)
                if key == "operators":
                    self.group_bar(page)
                box = self.filter_box(head, str(getattr(self.app, show, "")))
                field = getattr(self.app, "search_fields", {}).get(key)
                self.heads_own[key] += (box, field, getattr(field, "hint", ""), None)
            t, s, box, field, own_hint, was = self.heads_own[key]
            want = (title, sub) if self.simple else (t, s)
            if (head.t, head.s) != want:
                head.set(*want)
            if was != self.simple:                                      # the first time, and after the view was switched: the cards again, in the other words
                self.heads_own[key] = (t, s, box, field, own_hint, self.simple)
                self.set_hint(field, hint if self.simple else own_hint)
                if key == "operators":
                    self.chips_look()
                if box is not None:
                    if self.simple:
                        box.pack_forget()
                    elif not box.winfo_manager():
                        kids = box.master.pack_slaves()
                        box.pack(side="left", padx=(0, 10), **({"before": kids[0]} if kids else {}))
                getattr(self.app, fill)()

    group = ""

    def people(self, sections):
        ops = self.app.data.operators
        last = [["o%d" % i for i, o in enumerate(ops) if [o.get("id"), o.get("name")] == p] for p in self.app.data.config.get("recent_people") or []]
        return plain_people(sections, lambda key: G.group(ops[int(key[1:])]), self.group, [k for ks in last for k in ks])

    def group_bar(self, page):
        """the row of groups between the head and the list: one click shows only LEGO, only Battlefront ..."""
        self.chips = tk.Frame(page, bg=U.BG)
        self.chip = {}
        for g in ("",) + G.GROUPS:
            b = U.Button(self.chips, text=SHORT.get(g, g), kind="soft", command=lambda g=g: self.pick_group(g))
            b.pack(side="left", padx=(0, 6), pady=(0, 8))
            self.chip[g] = b
        self.chip_page = page
        self.chips_look()

    def chips_look(self):
        if self.simple and not self.chips.winfo_manager():
            self.chips.pack(fill="x", padx=26, after=self.chip_page.head)
        elif not self.simple:
            self.chips.pack_forget()
        for g, b in self.chip.items():
            kind = "primary" if g == self.group else "soft"
            if getattr(b, "_bw_kind", kind) != kind:
                b._bw_kind = kind
                b._bw_restyle()

    def pick_group(self, g):
        self.group = g
        self.chips_look()
        self.app.fill_ops()
        self.chip_page.cv.yview_moveto(0)

    def remember_person(self):
        """the last eight he picked stand at the top of the list next time"""
        o = self.app.op
        if not o:
            return
        me, c = [o.get("id"), o.get("name")], self.app.data.config
        c["recent_people"] = [me] + [p for p in c.get("recent_people") or [] if p != me][:7]
        self.app.keep()

    def plain_page(self, page, plain, empty):
        """from now on every list this page gets is put into plain words first, as long as the simple view is on"""
        own = page.set_sections

        def both(sections, nothing=None):
            if self.simple:
                try:
                    sections = plain(sections)
                    nothing = empty if nothing and " fits that" in nothing else nothing
                except Exception:                                       # noqa: BLE001 - then the launcher's own words stay
                    pass
            return own(sections, nothing)
        page.set_sections = both

    @staticmethod
    def set_hint(field, text):
        """the grey words in a search field"""
        if getattr(field, "hint", text) != text:
            field.hint = text
            if field.empty and field.focus_get() is not field.e:
                field.e.delete(0, "end")
                field.e.insert(0, text)

    @staticmethod
    def filter_box(head, var):
        """the box "Own body / All" or "All guns / ..." beside the search field of a page"""
        import tkinter.ttk as ttk
        for w in (head.right_w.winfo_children() if getattr(head, "right_w", None) is not None else ()):
            if isinstance(w, ttk.Combobox) and str(w.cget("textvariable")) == var:
                return w
        return None

    # ---- what is picked, what the game has
    def state(self):
        app = self.app
        s = {"simple": self.simple, "op": None, "gun": None, "game_op": None, "game_gun": None, "game_known": True,
             "ops_ready": bool(app.data.operators), "guns_ready": bool(app.guns) or hasattr(app, "gun_problem")}
        if app.op:
            s["op"] = (app.op.get("id"), str(app.op.get("name") or "your character"))
        if app.gun:
            s["gun"] = (app.gun, next((g["name"] for g in app.guns if g["key"] == app.gun), app.gun))
        try:
            import bw_class_to_game as game
            hero, gun = game.current(app.data.path("kronos"))
            if hero:
                s["game_op"] = (hero, next((str(o.get("name")) for o in app.data.operators if o.get("id") == hero and app.data.playable(o)), "character number %s" % hero))
            if gun:
                s["game_gun"] = (gun, next((g["name"] for g in app.guns if g["key"] == gun), gun))
            s["can_undo"] = game.can_undo(self.base(), app.data.path("kronos"))      # only while the game still has what was sent
        except Exception:                                               # noqa: BLE001 - no game folder, no picks yet: Home says so in plain words
            s["game_known"] = False
        rows = getattr(app, "game_maps", None)
        if rows and self.launcher is not None:
            words = [self.launcher.map_word(m) for m in self.launcher.one_each(rows)]
            s["maps_in"], s["maps_own"] = sum(w in IN_GAME for w in words), words.count("own_level")
        else:
            s["maps_in"], s["maps_problem"] = None, bool(getattr(app, "game_maps_problem", False))
        try:
            s["maps_ready"], s["updates"] = len(app.ready_maps()), len(self.updates_out())
        except Exception:                                               # noqa: BLE001
            s["maps_ready"], s["updates"] = 0, 0
        try:
            s["game_open"] = bool(U.bo7_running())
        except Exception:                                               # noqa: BLE001
            s["game_open"] = False
        try:
            import bw1_agent as AG
            s["ai"] = AG.describe_installed_ai(self.base())
        except Exception:                                               # noqa: BLE001
            s["ai"] = {}
        return s

    def updates_out(self):
        """the finished updates that can go in now (the launcher's own count when it has one: an update that waits for another one is not in it)"""
        own = getattr(self.app, "waiting_out", None)
        return own() if own is not None else [u for u in self.app.waiting.get("updates", []) if u.get("state") == "out"]

    def base(self):
        return getattr(self.launcher, "BASE_DIR", None) or __import__("pathlib").Path(__file__).resolve().parents[1]

    # ---- Home
    def quick_bar(self, parent):
        self.quick_frame = tk.Frame(parent, bg=U.BG)
        self.quick_items = None
        return self.quick_frame

    def refresh_quick(self):
        items = self.app.quick_tools()
        if items == self.quick_items:
            return
        self.quick_items = items
        for widget in self.quick_frame.winfo_children():
            widget.destroy()
        for k, name in items:
            label = name if len(name) <= 18 else name[:17] + "…"
            U.Button(self.quick_frame, text=label, kind="neutral", padx=8, pady=4,
                     command=lambda key=k, title=name: self.app.quick_open(key, title)).pack(side="left", padx=(0, 6))
        U.Button(self.quick_frame, text="Tools  Ctrl+K", kind="soft", padx=9, pady=4,
                 command=self.app.find_tool).pack(side="left")

    def home_page(self, parent):
        self.home = BigList(parent, "Home", "Do the steps from top to bottom. The gold step is always the next one.", self.home_click, right=self.quick_bar, fit=5)
        self.last = None
        self.refresh(force=True)
        return self.home

    def refresh(self, force=False):
        if self.home is None:
            return
        if force:
            self.refresh_quick()
        sections = steps(self.state())
        mark = json.dumps(sections, sort_keys=True, default=str)
        if force or mark != self.last:
            self.last, self.sections = mark, sections
            self.home.set_sections(sections)
            self.bar_look()

    def home_click(self, key, button):
        app = self.app
        if not button and key in ("send", "play", "undo", "all", "new", "report"):      # these change something: only their button does it
            return
        if key == "who":
            self.shell.show("operators")
            app.say("Press Pick on the character you want. Then go back to Home.")
        elif key == "gun":
            self.shell.show("armory")
            app.say("Press Pick on the gun you want. Then go back to Home.")
        elif key == "maps":
            self.shell.show("mymaps" if self.simple else "maps")
        elif key == "send":
            app.game_send()
        elif key == "play":
            app.start_game()
        elif key == "undo":
            app.game_undo()
        elif key == "new":
            if self.updates_out():
                if app.ready_maps():                                    # that window has the updates, the maps stand on their own page behind it
                    self.shell.show("mymaps" if self.simple else "maps")
                app.put_into_bo7()
            else:
                self.shell.show("mymaps" if self.simple else "maps")
        elif key == "report":
            self.save_report()
        elif key == "tools":
            app.find_tool()
        elif key == "help":
            self.shell.show("help")
        elif key == "ai":
            self.shell.show("blackwingai")
        elif key == "games":
            self.shell.show("bringgames")
        elif key == "all":
            self.toggle()
        self.refresh()

    # ---- the page Games: whole games into BO7
    def games_page(self, parent):
        try:
            import bw_games_page
            self.games = bw_games_page.Games(parent, self.app, BigList, self.base())
            return self.games.page
        except Exception as exc:                                        # noqa: BLE001 - the other pages work without it
            return BigList(parent, "Games", "This page could not be opened: %s" % exc, lambda *_a: None)

    # ---- the page Blackwing AI: the owner's own model
    ai = ai_early = None

    def ai_wake(self):
        """a moment after the start: wakes the AI, so it is ready when its page is opened. In a thread, looking for BO7 takes a moment"""
        if self.ai is not None or "--smoke-settings" in sys.argv:
            return

        def work():
            try:
                import bw_ai_page
                found.append(bw_ai_page.wake(self.base()))
            except Exception:                                           # noqa: BLE001 - then the page does it
                found.append(None)

        def look():
            try:
                if not found:
                    self.shell.after(200, look)
                elif found[0] is not None:
                    if self.ai is None:
                        self.ai_early = found[0]
                    else:                                               # the page was quicker
                        found[0].close()
            except tk.TclError:
                if found and found[0] is not None:
                    found[0].close()
        found = []
        threading.Thread(target=work, daemon=True).start()
        look()

    def ai_end(self, event):
        if event.widget is self.shell and self.ai_early is not None:
            early, self.ai_early = self.ai_early, None
            early.close()

    def ai_page(self, parent):
        try:
            import bw_ai_page
            early, self.ai_early = self.ai_early, None
            self.ai = bw_ai_page.Page(parent, self.app, self.base(), engine=(lambda: early) if early is not None and early.alive() else None)
            self.ai.make = None                                         # when it stops, the page starts a new one itself
            return self.ai.page
        except Exception as exc:                                        # noqa: BLE001 - the other pages work without it
            return BigList(parent, "Blackwing AI", "This page could not be opened: %s" % exc, lambda *_a: None)

    # ---- the simple Maps page
    def maps_page(self, parent):
        def right(p):
            f = tk.Frame(p, bg=U.BG)
            U.Button(f, text="Pick 2 maps", kind="primary", command=self.pick_two).pack(side="left", padx=(0, 8))
            U.Button(f, text="Look again", kind="neutral", command=self.app.look_again).pack(side="left")
            return f
        self.maps = BigList(parent, "Maps", "The maps in your game, and the finished ones you can put in.", self.maps_click, right=right, card_h=92)
        self.maps.pic = (150, 78)
        self.app.easy_maps = self.maps                                  # the launcher's own picture maker looks the page up by this name
        self.last_maps = None
        if not getattr(self.app, "game_maps", None) and not getattr(self.app, "game_maps_busy", False):
            self.app.load_game_maps()
        self.refresh_maps(force=True)
        return self.maps

    def refresh_maps(self, force=False):
        if self.maps is None:
            return
        app = self.app
        if getattr(app, "game_maps", None):
            app.game_map_sections()                                     # the launcher's own cards, with its own words
            sections, empty = simple_maps(getattr(app, "map_card_list", [])), "No map is in your game yet. Show all pages, then Maps & Modes, shows how to make one."
        else:
            sections, empty = [], ("The list of maps could not be read. Press Look again." if getattr(app, "game_maps_problem", False) else "Looking at your maps ... this can take a minute.")
        mark = json.dumps([sections, empty], sort_keys=True, default=str)
        if force or mark != self.last_maps:
            self.last_maps = mark
            self.map_pictures(sections)
            self.maps.set_sections(sections, empty)

    def map_pictures(self, sections):
        """the picture BO7 shows for the map; no picture = the hologram plan"""
        app, jobs, size = self.app, {}, self.maps.pic
        for s in sections:
            for c in s["cards"]:
                if not c["key"].startswith("g:"):
                    continue
                k, p = ("easymap", c["key"]), G.map_picture(app.data.path("kronos"), c["key"][2:])
                if app.pics.get(k) is None:
                    c["image"] = U.map_picture(self.maps, c["key"], c["state"] == "done", size)
                    if p and k not in app.pics:
                        jobs[k] = ("easy_maps", c["key"], G.cover, p, False, size)
                else:
                    c["image"] = app.pics[k]
        if jobs:
            app.want_art(jobs)

    def pick_two(self, own=""):
        """BO7 holds two maps of our own at a time: the small window that swaps them"""
        self.app.open_tool("bw_map_picker.pyw", "Pick 2 Maps", *([own] if own else []))

    def maps_click(self, key, button):
        if key == "rest":
            if button:
                self.shell.show("maps")
            return
        if button == "swap":
            self.pick_two(key[2:])
        elif button in ("send", "open"):
            self.app.pick_map(key, button)                              # the launcher's own handler: the same windows, the same questions
        elif not button:
            c = self.maps.card(key) or {}
            self.app.say("%s: %s" % (c.get("name", ""), c.get("sub", "")))

    # ---- Help
    def help_page(self, parent):
        page = tk.Frame(parent, bg=U.BG)
        U.PageHead(page, "Help", "Short answers. If something is not here, ask the grown-up who set this up.").pack(fill="x")
        hold = U.Scroll(page)
        hold.pack(fill="both", expand=True)
        look = U.look_of(page)
        qf, af = (look.font(14, semi=True), look.font(11)) if look else (("Segoe UI", 14, "bold"), ("Segoe UI", 11))
        self.help_labels = []
        for q, a in HELP:
            box = tk.Frame(hold.inside, bg=U.CARD, highlightbackground=U.CARD_LINE, highlightthickness=1)
            box.pack(fill="x", padx=26, pady=5)
            tk.Label(box, text=q, bg=U.CARD, fg=U.GOLD, font=qf, anchor="w", justify="left").pack(fill="x", padx=16, pady=(10, 2))
            lab = tk.Label(box, text=a, bg=U.CARD, fg=U.FG, font=af, anchor="w", justify="left", wraplength=760)
            lab.pack(fill="x", padx=16, pady=(0, 12))
            self.help_labels.append(lab)
        row = tk.Frame(hold.inside, bg=U.BG)
        row.pack(fill="x", padx=26, pady=(8, 20))
        U.Button(row, text="Back to Home", kind="primary", command=lambda: self.shell.show("home")).pack(side="left")
        hold.inside.bind("<Configure>", self.help_fit, add="+")
        hold.wheel()
        return page

    def help_fit(self, event):
        room = max(300, event.width - 90)
        for lab in self.help_labels:
            if int(lab.cget("wraplength")) != room:
                lab.configure(wraplength=room)


def attach(app):
    """called by the launcher at the end of Launcher.__init__. Never lets a fault of the easy side stop the launcher."""
    try:
        app.easy = Easy(app).attach()
    except Exception as exc:                                            # noqa: BLE001
        app.easy = None
        try:
            app.say("The Home page could not be made (%s). Everything else works." % exc, "warn")
        except Exception:                                               # noqa: BLE001
            pass
    return app.easy


def smoke(main, logs=None):
    """--smoke-easy: makes the window without showing it and walks through the easy side. -> exit code, 0 = everything is there.
    It presses nothing that changes the game and writes no setting (keep() is switched off for the test)."""
    root, app = main()
    root.withdraw()
    r = {"steps": []}

    def step(name, ok):
        r["steps"].append([name, bool(ok)])
        return bool(ok)
    try:
        app.keep = lambda: None
        e = getattr(app, "easy", None)
        if not step("easy side attached", e is not None):
            raise RuntimeError("no easy side")
        root.update()
        step("starts on Home", app.shell.key == "home")
        simple0 = e.simple
        if not e.simple:
            e.toggle()
        root.update()
        step("simple view lists %d pages" % len(SIMPLE), [k for k, _l, _on in app.shell.bar.items] == [k for k, _l in SIMPLE])
        step("builder parts hidden", all(not w.winfo_manager() for w, _i, _b in e.kept) and len(e.kept) >= 2)
        keys = [c["key"] for s in e.home.sections for c in s["cards"]]
        step("Home has the five steps", keys[:5] == ["who", "gun", "maps", "send", "play"])
        e.home_click("tools", "go")
        root.update()
        step("Home opens the tool library", "tools" in keys and app.shell.key == "tools" and bool(app.tool_matches))
        app.shell.show("home")
        step("Send is off with nothing picked", app.op or app.gun or not e.home.card("send")["buttons"][0].get("on", True))
        app.op, app.gun = {"id": -7, "name": "Smoke Test Hero"}, None
        app.summary()
        root.update()
        step("a pick shows on Home", "Smoke Test Hero" in e.home.card("who")["sub"] and e.home.card("send")["buttons"][0].get("on", True))
        app.op = None
        app.summary()
        for key, _label in SIMPLE:
            app.shell.show(key)
            root.update()
            step("page %s opens" % key, app.shell.key == key)
        step("Characters: a button for each group", len(e.chip) == len(G.GROUPS) + 1)
        e.pick_group("LEGO Star Wars")
        step("Characters: LEGO shows only LEGO", [s["title"] for s in app.ops.sections] == ["LEGO Star Wars"] and len(app.ops.sections[0]["cards"]) > 100)
        e.pick_group("")
        step("Characters: All shows every group", len(app.ops.sections) >= len(G.GROUPS))
        step("Maps have a place for pictures", e.maps is not None and bool(e.maps.pic))
        if getattr(e, "games", None) is not None:                       # game -> mode -> back again, and the start button asks first
            import time
            g, end = e.games, time.time() + 60
            while not g.states and time.time() < end:
                root.update()
                time.sleep(.02)
            g.engine, asked = (lambda: True), []
            g.ask = lambda *a, **k: (asked.append(a), False)[1]
            g.click("game:ghosts", "open")
            g.click("mode:extinction", "open")
            x = getattr(app, "extinction", None)
            step("Games: Ghosts, Extinction opens its own menu", app.shell.key == "extinction" and x is not None and x.at == "extinction_root")
            x.press("PLAY ONLINE"), x.press("CUSTOM MATCH")
            step("Extinction: Custom Match with 5 maps", x.at == "custom" and len(x.cards) == 5)
            x.back(), x.back(), x.press("ARMORY")
            step("Extinction: Armory with 16 upgrades", x.at == "armory" and len(x.badges) == 16)
            x.back()
            step("Extinction: Back ends on the Extinction menu", x.at == "extinction_root" and app.shell.key == "extinction")
            app.shell.show("bringgames")
            g.click("mode:extinction", "maps")
            step("Games: Ghosts, Extinction, its maps", g.page.card("map:mp_alien_town") is not None)
            g.back()
            g.start(g.game())
            step("Games: nothing starts without a yes", len(asked) <= 1 and "bw_port_game.py run" not in app.running)
            g.back()
            step("Games: back to the list", g.page.card("game:ghosts") is not None)
        else:
            step("Games page opens", False)
        try:
            import bw_ai_page
            bw_ai_page.smoke(app, e.base(), step)
        except ImportError:
            step("Blackwing AI: the page is in the program", False)
        app.shell.show("settings")
        root.update()
        step("a hidden page gets a place in the side bar", "settings" in [k for k, _l, _on in app.shell.bar.items])
        e.toggle()
        root.update()
        have = [k for k, _l, _on in app.shell.bar.items]
        step("all pages come back", all(k in have for k, _l in e.own) and have[0] == "home" and have[-1] == "help")
        step("builder parts are back", all(w.winfo_manager() for w, _i, _b in e.kept))
        if "lighttex" in app.shell.pages:
            app.shell.show("lighttex")
            root.update()
            step("Lighting & Textures page opens", app.shell.key == "lighttex")
        if e.simple != simple0:
            e.toggle()
    except Exception as exc:                                            # noqa: BLE001
        r["error"] = repr(exc)
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass
    r["ok"] = "error" not in r and all(ok for _n, ok in r["steps"])
    if logs is not None:
        try:
            logs.mkdir(parents=True, exist_ok=True)
            (logs / "smoke_easy.json").write_text(json.dumps(r, indent=2), encoding="utf-8")
        except OSError:
            pass
    return 0 if r["ok"] else 1


# WORDS: what each sentence above stands on, so nobody "improves" one into a promise the code does not keep.
#   "writes your character and one gun into BO7's saved picks"      tools/bw_class_to_game.py send(): kronos/bo6/picks.json, one custom gun
#   "It shows you first what it sends"                              Launcher.game_send(): askokcancel "BO7 will get: ..."
#   "the game uses them the next time it starts"                    bw_class_to_game.send(): "Sent. BO7 uses it at its next start."
#   "BO7 must be closed"                                            bw_class_to_game._closed(), Launcher.start_game / put windows refuse
#   "Undo last Send brings back the picks from before"              bw_class_to_game.undo(): only while BO7 has not saved newer picks
#   "A black window opens, checks the files, makes a backup, asks"  Launcher.put_map_in() -> tools/bw_waiting.py put <package>
#   "You choose the map inside BO7"                                 Launcher.map_can_go(): "it is in BO7 already", nothing is sent for it
#   "Opens Black Ops 7. It asks you first."                         Launcher.start_game(): askokcancel, then KronosLauncher.exe
