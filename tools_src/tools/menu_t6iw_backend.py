r"""menu_t6iw_backend.py - Menu Maker layout -> in-game GSC HUD MENU for the private-server / offline clients
(12-01, claude-plutonium-iw4x):

    bo2   Black Ops II zombies, Plutonium T6   -> D:\zm_bo7_staging\bo2_plutonium_export\menu\scripts\zm\bw_menu.gsc
    iw4x  Modern Warfare 2 (2009), IW4x         -> D:\zm_bo7_staging\iw4x_export\menu\scripts\bw_menu.gsc
    iw5   Modern Warfare 3 (2011), Plutonium IW5 -> D:\zm_bo7_staging\plutonium_iw5_export\menu\scripts\bw_menu.gsc

PLUGIN HOOK for tools\menu_maker_core.py (claude-menu-maker owns that file; this module never edits it):
    import menu_t6iw_backend as MB
    MB.TARGETS            -> [{"key": "bo2", "label": "BO2 (Plutonium T6)", "out": <dir>}, ...]
    MB.build(layout, game, out=None) -> result dict {"ok", "out", "files", "items", "skipped", "errors", "verified"}
    MB.normalize_layout(layout)       -> the layout as this backend reads it (tolerant, see below)
CLI:  py -3.12 tools\menu_t6iw_backend.py --game bo2|iw4x|iw5|all [--layout <layout.json>]   (no layout = the demo menu)

Layout (tolerant: "pages" or "menus", "items" / "options" / "entries", "label" / "text" / "name", "arg" / "value"):
    {"title": "BLACKWING", "pages": [{"id": "main", "title": "Main", "items": [
        {"label": "Player >", "action": "page", "arg": "player"},
        {"label": "God mode", "action": "god"}, ...]}]}
    item "games": ["bo2"] limits an item to some targets. Actions: page <id>, back, close, say <text>,
    dvar_toggle <dvar>, dvar_set <dvar> <arg2>, points <n>, max_ammo, give_weapon <name>, perk <id>, god, speed <pct>,
    waves (iw: start / stop the wave script). An action a target cannot do is left out of that target (listed in
    "skipped"), never guessed.

Controls: BO2 = hold ADS + melee to open, ADS / fire = up / down, USE = pick, melee = back (button polling, T6 has no
player command binds). IW4x / IW5 = notifyOnPlayerCommand binds: +actionslot 1 opens / up, +actionslot 2 down,
+activate pick, +melee back (+melee_zoom too) - layout "controls" may rename the binds for IW.
Text overflow: every label is SetText once per page draw; after 40 draws the strings after an anchor element are
cleared (ClearAllTextAfterHudElem) - the usual fix for the configstring limit on these engines (UNVERIFIED here).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import t6iw_target as TT  # noqa: E402

TARGETS = [{"key": g, "label": TT.TARGET_NAMES[g], "out": os.path.join(TT.DEFAULT_OUT[g], "menu")} for g in TT.GAMES]
ACTIONS = {"page", "back", "close", "say", "dvar_toggle", "dvar_set", "points", "max_ammo", "give_weapon", "perk", "god",
           "speed", "waves"}
NOT_ON = {"iw4x": {}, "iw5": {}, "bo2": {"waves": "the wave script is for MW2 / MW3 (BO2 zombies has rounds)"}}
MAX_LINES = 12
REL = {"bo2": os.path.join("scripts", "zm", "bw_menu.gsc"), "iw4x": os.path.join("scripts", "bw_menu.gsc"),
       "iw5": os.path.join("scripts", "bw_menu.gsc")}

DEMO_LAYOUT = {
    "title": "BLACKWING",
    "pages": [
        {"id": "main", "title": "Blackwing Menu", "items": [
            {"label": "Player >", "action": "page", "arg": "player"},
            {"label": "Weapons >", "action": "page", "arg": "weapons"},
            {"label": "Blackwing perks >", "action": "page", "arg": "perks", "games": ["bo2"]},
            {"label": "Buffs >", "action": "page", "arg": "buffs", "games": ["iw4x", "iw5"]},
            {"label": "Wave survival on / off", "action": "waves"},
            {"label": "Close", "action": "close"}]},
        {"id": "player", "title": "Player", "items": [
            {"label": "God mode on / off", "action": "god"},
            {"label": "+5000 points", "action": "points", "arg": 5000},
            {"label": "Max ammo", "action": "max_ammo"},
            {"label": "Speed 120 %", "action": "speed", "arg": 120},
            {"label": "Speed normal", "action": "speed", "arg": 100},
            {"label": "Back", "action": "back"}]},
        {"id": "weapons", "title": "Weapons", "items": [
            {"label": "Ray Gun", "action": "give_weapon", "arg": "ray_gun_zm", "games": ["bo2"]},
            {"label": "Ray Gun Mark II", "action": "give_weapon", "arg": "raygun_mark2_zm", "games": ["bo2"]},
            {"label": "ACR", "action": "give_weapon", "arg": "masada_mp", "games": ["iw4x"]},
            {"label": "Intervention", "action": "give_weapon", "arg": "cheytac_mp", "games": ["iw4x"]},
            {"label": "ACR 6.8", "action": "give_weapon", "arg": "iw5_acr_mp", "games": ["iw5"]},
            {"label": "MSR", "action": "give_weapon", "arg": "iw5_msr_mp", "games": ["iw5"]},
            {"label": "Back", "action": "back"}]},
        {"id": "perks", "title": "Blackwing perks", "items": [
            {"label": "Headhunter", "action": "perk", "arg": "headhunter"},
            {"label": "Second Wind", "action": "perk", "arg": "second_wind"},
            {"label": "Electric Cherry", "action": "perk", "arg": "electric_cherry"},
            {"label": "Back", "action": "back"}]},
        {"id": "buffs", "title": "Buffs", "items": [
            {"label": "Every buff", "action": "perk", "arg": "all"},
            {"label": "Clear buffs", "action": "perk", "arg": "clear"},
            {"label": "Back", "action": "back"}]},
    ],
}


def _first(d, *keys, default=None):
    for k in keys:
        if isinstance(d, dict) and d.get(k) not in (None, ""):
            return d[k]
    return default


def normalize_layout(layout):
    """-> {"title", "controls", "pages": [{"id", "title", "items": [{"label", "action", "arg", "arg2", "games"}]}]}"""
    layout = layout or DEMO_LAYOUT
    pages_in = _first(layout, "pages", "menus", "screens", default=[])
    if isinstance(pages_in, dict):
        pages_in = [dict(v, id=k) if isinstance(v, dict) else {"id": k, "items": v} for k, v in pages_in.items()]
    pages = []
    for i, p in enumerate(pages_in):
        items = []
        for it in _first(p, "items", "options", "entries", "buttons", default=[]) or []:
            if isinstance(it, str):
                it = {"label": it, "action": "say", "arg": it}
            act = str(_first(it, "action", "type", "do", default="say")).strip().lower()
            act = {"submenu": "page", "open": "page", "goto": "page", "exit": "close", "print": "say", "toggle": "dvar_toggle",
                   "dvar": "dvar_set", "weapon": "give_weapon", "give": "give_weapon", "godmode": "god", "ammo": "max_ammo",
                   "score": "points", "money": "points", "buff": "perk"}.get(act, act)
            items.append({"label": str(_first(it, "label", "text", "name", "title", default="?"))[:40], "action": act,
                          "arg": _first(it, "arg", "value", "target", "page", "id", default=""),
                          "arg2": _first(it, "arg2", "value2", default=""), "games": it.get("games") or list(TT.GAMES)})
        pages.append({"id": TT.safe_id(_first(p, "id", "name", default="page%d" % i)),
                      "title": str(_first(p, "title", "name", "id", default="Menu"))[:40], "items": items})
    if not pages:
        pages = [{"id": "main", "title": "Menu", "items": [{"label": "Close", "action": "close", "arg": "", "arg2": "",
                                                              "games": list(TT.GAMES)}]}]
    ctl = dict({"open": "+actionslot 1", "up": "+actionslot 1", "down": "+actionslot 2", "pick": "+activate",
                "back": "+melee"}, **(layout.get("controls") or {}))
    return {"title": str(layout.get("title") or "BLACKWING")[:30], "controls": ctl, "pages": pages}


# ------------------------------------------------------------------ GSC pieces
COMMON = r"""
init()
{
    if(GetDvar("bw_menu") == "0")
        return;
    PrecacheShader("white");
    PrecacheShader("black");
    level.bw_menu_title = @@TITLE@@;
    level.bw_menu_draws = 0;
    level.bw_menu_anchor = NewHudElem();
    level.bw_menu_anchor SetText("bw_menu");
    level.bw_menu_anchor.alpha = 0;
    level.bw_mp = [];
    level.bw_mpid = [];
    bw_menu_data();
    level thread bw_menu_connect();
}

bw_menu_page(id, title)
{
    s = SpawnStruct();
    s.id = id;
    s.title = title;
    s.lab = [];
    s.act = [];
    s.arg = [];
    s.arg2 = [];
    level.bw_mpid[id] = level.bw_mp.size;
    level.bw_mp[level.bw_mp.size] = s;
    return s;
}

bw_menu_item(s, label, act, arg, arg2)
{
    n = s.lab.size;
    s.lab[n] = label;
    s.act[n] = act;
    s.arg[n] = arg;
    s.arg2[n] = arg2;
}

bw_menu_connect()
{
    while(true)
    {
        level waittill("connected", p);
        p thread bw_menu_player();
    }
}

bw_menu_player()
{
    self endon("disconnect");
    self.bw_menu_open = false;
    self.bw_menu_page = 0;
    self.bw_menu_cur = 0;
    self.bw_menu_stack = [];
    self.bw_menu_hud = [];
    self.bw_god = false;
@@BINDS@@
    self waittill("spawned_player");
    self IPrintLn("^3" + level.bw_menu_title + "^7 menu: @@OPEN_HINT@@");
    self thread bw_menu_input();
    self thread bw_menu_god();
}

bw_menu_hud_text(x, y, scale)
{
    h = NewClientHudElem(self);
    h.horzAlign = "center";
    h.vertAlign = "middle";
    h.alignX = "left";
    h.alignY = "top";
    h.x = x;
    h.y = y;
    h.font = "objective";
    h.fontScale = scale;
    h.sort = 3;
    h.foreground = true;
    h.archived = false;
    h.hideWhenInMenu = true;
    return h;
}

bw_menu_hud_box(x, y, w, ht, shader, alpha, sort)
{
    h = NewClientHudElem(self);
    h.horzAlign = "center";
    h.vertAlign = "middle";
    h.alignX = "left";
    h.alignY = "top";
    h.x = x;
    h.y = y;
    h.sort = sort;
    h.alpha = alpha;
    h.foreground = true;
    h.archived = false;
    h.hideWhenInMenu = true;
    h SetShader(shader, w, ht);
    return h;
}

bw_menu_settext(h, txt)
{
    level.bw_menu_draws++;
    if(level.bw_menu_draws > 40)
    {
        level.bw_menu_draws = 0;
        level.bw_menu_anchor ClearAllTextAfterHudElem();
        ps = @@PLAYERS@@;
        for(i = 0; i < ps.size; i++)
        {
            if(isdefined(ps[i].bw_menu_open) && ps[i].bw_menu_open && ps[i] != self)
                ps[i] thread bw_menu_draw();
        }
    }
    h SetText(txt);
}

bw_menu_show()
{
    if(self.bw_menu_open)
        return;
    self.bw_menu_open = true;
    self.bw_menu_hud["bg"] = self bw_menu_hud_box(-160, -150, 320, 300, "black", 0.65, 1);
    self.bw_menu_hud["bar"] = self bw_menu_hud_box(-160, -110, 320, 18, "white", 0.35, 2);
    self.bw_menu_hud["title"] = self bw_menu_hud_text(-150, -145, 1.8);
    for(i = 0; i < @@MAX@@; i++)
        self.bw_menu_hud["l" + i] = self bw_menu_hud_text(-150, -110 + i * 20, 1.3);
    self bw_menu_draw();
}

bw_menu_hide()
{
    if(!self.bw_menu_open)
        return;
    self.bw_menu_open = false;
    keys = GetArrayKeys(self.bw_menu_hud);
    for(i = 0; i < keys.size; i++)
    {
        if(isdefined(self.bw_menu_hud[keys[i]]))
            self.bw_menu_hud[keys[i]] Destroy();
    }
    self.bw_menu_hud = [];
}

bw_menu_first()
{
    first = 0;
    if(self.bw_menu_cur >= @@MAX@@)
        first = self.bw_menu_cur - @@MAX@@ + 1;
    return first;
}

bw_menu_draw()
{
    if(!self.bw_menu_open)
        return;
    pg = level.bw_mp[self.bw_menu_page];
    self bw_menu_settext(self.bw_menu_hud["title"], "^3" + level.bw_menu_title + "^7 - " + pg.title);
    first = self bw_menu_first();
    for(i = 0; i < @@MAX@@; i++)
    {
        k = first + i;
        if(k < pg.lab.size)
            self bw_menu_settext(self.bw_menu_hud["l" + i], pg.lab[k]);
        else
            self bw_menu_settext(self.bw_menu_hud["l" + i], "");
    }
    self bw_menu_bar();
}

bw_menu_bar()
{
    self.bw_menu_hud["bar"].y = -110 + (self.bw_menu_cur - self bw_menu_first()) * 20;
}

bw_menu_move(d)
{
    pg = level.bw_mp[self.bw_menu_page];
    if(!pg.lab.size)
        return;
    old = self bw_menu_first();
    self.bw_menu_cur = self.bw_menu_cur + d;
    if(self.bw_menu_cur < 0)
        self.bw_menu_cur = pg.lab.size - 1;
    if(self.bw_menu_cur >= pg.lab.size)
        self.bw_menu_cur = 0;
    if(self bw_menu_first() != old)
        self bw_menu_draw();
    else
        self bw_menu_bar();
}

bw_menu_back()
{
    if(!self.bw_menu_stack.size)
    {
        self bw_menu_hide();
        return;
    }
    n = self.bw_menu_stack.size - 1;
    self.bw_menu_page = self.bw_menu_stack[n];
    self.bw_menu_stack[n] = undefined;
    self.bw_menu_cur = 0;
    self bw_menu_draw();
}

bw_menu_key(k)
{
    if(!self.bw_menu_open)
    {
        if(k == "open")
            self bw_menu_show();
        return;
    }
    if(k == "up" || k == "open")
        self bw_menu_move(-1);
    else if(k == "down")
        self bw_menu_move(1);
    else if(k == "pick")
        self bw_menu_pick();
    else if(k == "back")
        self bw_menu_back();
}

bw_menu_pick()
{
    pg = level.bw_mp[self.bw_menu_page];
    if(self.bw_menu_cur >= pg.lab.size)
        return;
    a = pg.act[self.bw_menu_cur];
    v = pg.arg[self.bw_menu_cur];
    v2 = pg.arg2[self.bw_menu_cur];
    if(a == "page")
    {
        if(!isdefined(level.bw_mpid[v]))
            return;
        self.bw_menu_stack[self.bw_menu_stack.size] = self.bw_menu_page;
        self.bw_menu_page = level.bw_mpid[v];
        self.bw_menu_cur = 0;
        self bw_menu_draw();
    }
    else if(a == "back")
        self bw_menu_back();
    else if(a == "close")
        self bw_menu_hide();
    else if(a == "say")
        self IPrintLn(v);
    else if(a == "dvar_toggle")
    {
        if(GetDvar(v) == "1")
            SetDvar(v, "0");
        else
            SetDvar(v, "1");
        self IPrintLn(v + " = " + GetDvar(v));
    }
    else if(a == "dvar_set")
    {
        SetDvar(v, v2);
        self IPrintLn(v + " = " + v2);
    }
    else if(a == "god")
    {
        self.bw_god = !self.bw_god;
        if(self.bw_god)
            self IPrintLn("God mode ^2on");
        else
            self IPrintLn("God mode ^1off");
    }
    else if(a == "speed")
        self SetMoveSpeedScale(int(v) / 100);
    else if(a == "max_ammo")
    {
        ws = self GetWeaponsList();
        for(i = 0; i < ws.size; i++)
            self GiveMaxAmmo(ws[i]);
    }
    else
        self bw_menu_game_action(a, v, v2);
}

bw_menu_god()
{
    self endon("disconnect");
    while(true)
    {
        wait(0.05);
        if(self.bw_god && isalive(self) && self.health < self.maxhealth)
            self.health = self.maxhealth;
    }
}
"""

INPUT_T6 = r"""
// T6 has no player command binds: buttons are polled
bw_menu_input()
{
    self endon("disconnect");
    while(true)
    {
        wait(0.05);
        if(!self.bw_menu_open)
        {
            if(self AdsButtonPressed() && self MeleeButtonPressed())
            {
                self bw_menu_key("open");
                wait(0.4);
            }
            continue;
        }
        if(self AdsButtonPressed())
        {
            self bw_menu_key("up");
            wait(0.15);
        }
        else if(self AttackButtonPressed())
        {
            self bw_menu_key("down");
            wait(0.15);
        }
        else if(self UseButtonPressed())
        {
            self bw_menu_key("pick");
            wait(0.3);
        }
        else if(self MeleeButtonPressed())
        {
            self bw_menu_key("back");
            wait(0.3);
        }
    }
}

bw_menu_game_action(a, v, v2)
{
    if(a == "points")
        self maps\mp\zombies\_zm_score::add_to_player_score(int(v));
    else if(a == "give_weapon")
    {
        if(isdefined(level.zombie_weapons[v]))
            self maps\mp\zombies\_zm_weapons::weapon_give(v);
        else
            self IPrintLn(v + " is not on this map");
    }
    else if(a == "perk")
    {
        // handled by scripts\zm\bw_perks.gsc (Perk Maker, Target BO2) - it serves player 1
        SetDvar("bw_perk_cmd", "give " + v);
    }
}
"""

INPUT_IW = r"""
// IW4 / IW5: player command binds -> notifies, one small thread per key
bw_menu_input()
{
    self thread bw_menu_listen("bw_m_open", "open");
    self thread bw_menu_listen("bw_m_up", "up");
    self thread bw_menu_listen("bw_m_down", "down");
    self thread bw_menu_listen("bw_m_pick", "pick");
    self thread bw_menu_listen("bw_m_back", "back");
}

bw_menu_listen(note, k)
{
    self endon("disconnect");
    while(true)
    {
        self waittill(note);
        self bw_menu_key(k);
    }
}

bw_menu_game_action(a, v, v2)
{
    if(a == "points")
    {
        if(!isdefined(self.bw_credits))
            self.bw_credits = 0;
        self.bw_credits = self.bw_credits + int(v);
        self IPrintLn("Credits: " + self.bw_credits);
    }
    else if(a == "give_weapon")
    {
        self GiveWeapon(v);
        self SwitchToWeapon(v);
    }
    else if(a == "perk")
        self notify("bw_buff_give", v);
    else if(a == "waves")
    {
        if(GetDvar("bw_waves") == "1")
            SetDvar("bw_waves", "0");
        else
            SetDvar("bw_waves", "1");
        self IPrintLn("bw_waves = " + GetDvar("bw_waves"));
    }
}
"""

HEADS = {"bo2": "#include maps\\mp\\_utility;\n#include common_scripts\\utility;\n#include maps\\mp\\zombies\\_zm_utility;\n",
         "iw4x": "#include maps\\mp\\_utility;\n#include common_scripts\\utility;\n",
         "iw5": "#include maps\\mp\\_utility;\n#include common_scripts\\utility;\n"}


def make_gsc(L, game):
    """normalized layout -> (gsc text, kept items, skipped items)"""
    kept, skipped = [], []
    data = ["bw_menu_data()", "{"]
    ids = {p["id"] for p in L["pages"]}
    for pi, p in enumerate(L["pages"]):
        data.append("    p = bw_menu_page(%s, %s);" % (TT.gsc_str(p["id"]), TT.gsc_str(p["title"])))
        for it in p["items"]:
            why = None
            if game not in [TT.ALIASES.get(str(g).lower(), str(g).lower()) for g in it["games"]]:
                why = "item limited to %s" % ",".join(map(str, it["games"]))
            elif it["action"] not in ACTIONS:
                why = "unknown action %r" % it["action"]
            elif it["action"] in NOT_ON[game]:
                why = NOT_ON[game][it["action"]]
            elif it["action"] == "page" and TT.safe_id(it["arg"]) not in ids:
                why = "page %r does not exist" % it["arg"]
            if why:
                skipped.append({"page": p["id"], "label": it["label"], "action": it["action"], "why": why})
                continue
            arg = TT.safe_id(it["arg"]) if it["action"] == "page" else str(it["arg"])
            data.append("    bw_menu_item(p, %s, %s, %s, %s);" % (TT.gsc_str(it["label"]), TT.gsc_str(it["action"]),
                                                                  TT.gsc_str(arg), TT.gsc_str(it["arg2"])))
            kept.append({"page": p["id"], "label": it["label"], "action": it["action"]})
    data.append("}")
    if game == "bo2":
        binds, hint, inp, players = "", "hold ADS + melee", INPUT_T6, "get_players()"
    else:
        c = L["controls"]
        binds = "\n".join('    self notifyOnPlayerCommand("%s", %s);' % (n, TT.gsc_str(c[k])) for n, k in
                          (("bw_m_open", "open"), ("bw_m_down", "down"), ("bw_m_pick", "pick"), ("bw_m_back", "back")))
        if c["up"] != c["open"]:
            binds += '\n    self notifyOnPlayerCommand("bw_m_up", %s);' % TT.gsc_str(c["up"])
        binds += '\n    self notifyOnPlayerCommand("bw_m_back", "+melee_zoom");'
        hint, inp, players = "press %s" % c["open"], INPUT_IW, "level.players"
    body = (COMMON.replace("@@TITLE@@", TT.gsc_str(L["title"])).replace("@@BINDS@@", binds).replace("@@OPEN_HINT@@", hint)
            .replace("@@MAX@@", str(MAX_LINES)).replace("@@PLAYERS@@", players))
    head = ("// bw_menu.gsc - Blackwing in-game menu for %s. Generated %s by tools/menu_t6iw_backend.py from a Menu Maker\n"
            "// layout. Private-server / offline only. UNVERIFIED (not run on this PC). Dvar bw_menu 0 = off.\n"
            % (TT.GAME_TITLE[game], TT.stamp()))
    return head + HEADS[game] + body + inp + "\n" + "\n".join(data) + "\n", kept, skipped


README = """BLACKWING MENU FOR {title} - generated {stamp}
{bar}
STATUS: {verified}
Private-server / offline only. Never for games with online anti-cheat (BO4, Cold War, Vanguard, MW2019+, BO6 / BO7 online).

File: {rel}
Install: copy it to {script_dir}\\bw_menu.gsc and start a private match / solo game. Nothing to compile.
Open: {open}
{controls}
Pages: {pages}   items kept: {kept}   left out: {nskip}
{skipped}
Notes
   - {extra}
   - Labels are SetText once per page draw; after 40 draws the anchor clears the strings (overflow fix, UNVERIFIED).
   - Dvar bw_menu 0 turns the menu off.
"""


def build(layout, game, out=None):
    game = TT.norm_game(game)
    L = normalize_layout(layout)
    res = {"ok": False, "game": game, "out": None, "files": [], "items": 0, "skipped": [], "errors": [],
           "verified": TT.verified_label(game)}
    out = os.path.abspath(out or TT.out_dir(game, "menu"))
    res["out"] = out
    gsc, kept, skipped = make_gsc(L, game)
    path = os.path.join(out, REL[game])
    TT.write_text(path, gsc)
    res["files"].append(path)
    res["items"], res["skipped"] = len(kept), skipped
    res["errors"] += ["lint: " + p for p in TT.lint_gsc(gsc, game)]
    if game == "bo2":
        ctl = "   ADS = up, fire = down, USE = pick, melee = back"
        extra = "'Blackwing perks' items need scripts\\zm\\bw_perks.gsc (Perk Maker, Target BO2); they serve player 1."
        opn = "hold ADS + melee"
    else:
        c = L["controls"]
        ctl = "   %s = up, %s = down, %s = pick, %s / +melee_zoom = back" % (c["up"], c["down"], c["pick"], c["back"])
        extra = ("'Buffs' and 'Wave survival' items need scripts\\bw_buffs.gsc / bw_waves.gsc (iw_mods_gen.py). "
                 "Points = credits for those scripts (MP has no zombie points).")
        opn = "press %s (bound by the script: notifyOnPlayerCommand)" % c["open"]
    skip_txt = "\n".join("   - [%s] %s (%s): %s" % (s["page"], s["label"], s["action"], s["why"]) for s in skipped) or "   (none)"
    TT.write_text(os.path.join(out, "README.txt"), README.format(
        title=TT.GAME_TITLE[game].upper(), stamp=TT.stamp(), bar="=" * 100, verified=res["verified"], rel=REL[game],
        script_dir=TT.SCRIPT_DIR[game], open=opn, controls=ctl, pages=len(L["pages"]), kept=len(kept), nskip=len(skipped),
        skipped=skip_txt, extra=extra))
    TT.write_json(os.path.join(out, "menu_layout_used.json"), L)
    res["ok"] = not res["errors"]
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="Menu Maker layout -> GSC HUD menu for BO2 Plutonium / IW4x / Plutonium IW5")
    ap.add_argument("--game", required=True, help="bo2 / iw4x / iw5 / all")
    ap.add_argument("--layout", default=None, help="layout JSON (default: the demo menu)")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    layout = None
    if a.layout:
        with open(a.layout, encoding="utf-8") as fh:
            layout = json.load(fh)
    games = TT.GAMES if a.game == "all" else (TT.norm_game(a.game),)
    allres = [build(layout, g, a.out if len(games) == 1 else None) for g in games]
    for r in allres:
        print("[%s] %s: %d items, %d left out -> %s" % (r["game"], "OK" if r["ok"] else "PROBLEMS", r["items"], len(r["skipped"]), r["out"]))
        for e in r["errors"]:
            print("FAIL " + e)
    print("RESULT " + json.dumps(allres))
    return 0 if all(r["ok"] for r in allres) else 1


if __name__ == "__main__":
    sys.exit(main())
