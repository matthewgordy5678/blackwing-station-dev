"""Mode Maker match simulator (12-25): plays a rule set round by round with the SAME math as the game script.

The game script is GSC_RUNTIME in mode_blocks.py (bw_rs_*). What is the same here:
  - a new round pays 'per round + grow x round' from round 2 on, then tokens, then the boss wave, then the pick offer;
  - every payout stops at the cap (cap + Bigger bank), points have no cap;
  - damage: 100 + damage % + headshot % + boss % are ADDED, then the hit is cut to a whole number, never below 1;
  - a kill pays per kill + per kill x round + kill bonus, + headshot, + boss;
  - a boss has base + per round x (round - 1), x its own %, x the wave's %, x players, never above its maximum;
  - points are put aside in a wave with frozen points and come back when it is cleared;
  - out of currency in a wave with that lose rule = down.
What is a guess, because BO7 does not tell it: how many zombies a round has, their health, a boss with 'stock' health, how well you
shoot, and that you spend like a careful player. Rows with such a boss carry a ~.

No file is written, no game is touched. mode_blocks.preview calls simulate().
"""
import copy

STEPS = 10                    # a round is played in 10 slices, so running dry in the middle of a wave is seen
DIFFICULTY = {1: 1.5, 2: 0.8, 3: 0.6, 4: 0.4}          # zm_blackwing_rules.gsc: what the players' bullets do
GOAL_ROUND = {4: 20, 5: 30, 6: 50}
GOAL_ESSENCE = {1: 50000, 2: 100000, 3: 250000}
GOAL_PAY = 5000
LADDER = 19
STOCK_KILL, STOCK_HEAD = 60, 40                        # a fair guess of BO7's own payout per kill


def zombies_in_round(rn, players=1):
    """BO-style horde size of the whole team (an estimate: BO7 keeps its own numbers)"""
    early = {1: 6, 2: 8, 3: 13, 4: 18}
    n = early[rn] if rn in early else int(24 * (rn / 5.0 if rn < 10 else rn * 0.15))
    return int(n * (1 + 0.5 * (players - 1)))


def zombie_hp(rn):
    """an estimate too"""
    hp = 150
    for r in range(2, rn + 1):
        hp = hp + 100 if r < 10 else int(hp * 1.1)
    return hp


def boss_health(enemy, rn, hp_pct, players, zombie):
    """(health, guessed?) the way bw_rs_boss_spawn sets it"""
    h = (enemy or {}).get("health") or {}
    guessed = h.get("mode") != "linear"
    hp = max(3000, zombie * 20) if guessed else int(h.get("base", 150)) + int(h.get("per_round", 0)) * (rn - 1)
    hp = int(hp * int(h.get("pct", 100)) / 100)
    hp = int(hp * hp_pct / 100)
    if players > 1 and int(h.get("per_player_pct", 0) or 0) >= 1:
        hp = int(hp * (100 + int(h["per_player_pct"]) * (players - 1)) / 100)
    top = int(h.get("max", 0) or 0)
    if top >= 1:
        hp = min(hp, top)
    return max(1, hp), guessed


def hit(base, pct):
    """one hit after the script's damage rule"""
    return base if pct == 100 else max(1, int(base * pct / 100))


def shots_for(hp, body, head, share):
    """bullets that must land to kill something, with a share of headshots"""
    mix = (1 - share) * body + share * head
    return max(1, -(-hp // max(1, int(mix))))


def _i(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def simulate(blocks, stats, price_fn, rounds=30, gun_damage=100, headshot_share=30, headshot_mult=2.0, players=1,
             enemies=None, rules=None, accuracy=100, meta_levels=None):
    """one careful player of the team, round by round. blocks: every block with its defaults; rules: what the card sets."""
    en = enemies or {}
    rules = {k: _num(v) for k, v in (rules or {}).items()}
    eco, shop, wv, pk, mt = (copy.deepcopy(blocks[b]) for b in ("economy", "shop", "waves", "pick3", "meta"))
    players = max(1, _i(players, 1))
    share = max(0.0, min(1.0, _i(headshot_share) / 100.0))
    if rules.get("bw_rule_headshots", 0) >= 1:
        share = 1.0                                    # body hits do nothing at all
    aim = max(5, min(100, _i(accuracy, 100))) / 100.0
    eco_on = bool(eco.get("on"))
    cur = eco.get("currency", "points") if eco_on else "points"
    items = [r for r in shop.get("items") or [] if (stats.get(r.get("stat")) or {}).get("gsc")] if shop.get("on") else []
    pool = [r for r in pk.get("pool") or [] if (stats.get(r.get("stat")) or {}).get("gsc")] if pk.get("on") else []
    ups = [r for r in mt.get("upgrades") or [] if (stats.get(r.get("stat")) or {}).get("gsc")] if mt.get("on") else []
    waves = bool(wv.get("on") and wv.get("bosses"))
    freeze = bool(wv.get("no_wall_buys"))
    lv = {id(r): 0 for r in items}
    picks = {}
    meta_levels = meta_levels or {}
    tot = {}

    def recalc():
        tot.clear()
        tot.update({k: 0 for k in stats})
        for r in items:
            tot[r["stat"]] += _i(r.get("step")) * lv[id(r)]
        for k, v in picks.items():
            tot[k] += v
        for r in ups:
            tot[r["stat"]] += _i(r.get("step")) * min(_i(meta_levels.get(r.get("id"))), _i(r.get("max"), 1))

    recalc()
    cap_base = _i(eco.get("cap")) if eco_on and cur in ("ammo", "counter") else 0

    def cap():
        return cap_base + tot["currency_cap"] if cap_base >= 1 else 0

    money = [0]

    def pay(n):
        """bw_rs_add: what really arrives"""
        n = int(n)
        if n < 1:
            return 0
        top = cap()
        if top >= 1:
            n = min(n, top - money[0])
        if n < 1:
            return 0
        money[0] += n
        return n

    first = _i(rules.get("bw_rule_start_round"))
    rn = first if first > 1 else 1
    if eco_on:
        money[0] = _i(eco.get("start")) + tot["start_bonus"]
    else:
        money[0] = 500 + tot["start_bonus"]
    start_note = ""
    if cur == "points":
        money[0] += _i(rules.get("bw_start_points"))
        if first > 1:
            money[0] += min(first * 1000, 100000)
            start_note = "STARTS AT ROUND %d (+%d points)" % (first, min(first * 1000, 100000))
    elif first > 1:
        start_note = "STARTS AT ROUND %d" % first
    endless = rules.get("bw_inf_ammo", 0) >= 1
    refill = rules.get("bw_round_ammo", 0) >= 1 or rules.get("bw_gungame", 0) >= 1
    diff = DIFFICULTY.get(int(rules.get("bw_rule_difficulty", 0)), 1.0)
    goal = int(rules.get("bw_p2_goal", 0))
    ending = rules.get("bw_p2_ending", 0) >= 1
    ladder = 10 if rules.get("bw_sw_gauntlet", 0) >= 1 or rules.get("bw_gungame", 0) == 1 else \
        5 if rules.get("bw_gungame", 0) == 2 else 0
    ladder_done = goal_done = False
    rows, tokens, wave_no, all_kills, acc = [], 0, 0, 0, 0
    essence = [_i(rules.get("bw_start_points")) + (min(first * 1000, 100000) if first > 1 else 0)]   # earned by one player, the goal counts it
    convert = eco_on and cur != "points" and eco.get("stock_points") == "convert"

    for _k in range(int(rounds)):
        ev = [start_note] if start_note else []
        start_note = ""
        earned = used = spent = 0
        opened = money[0]
        # ---- bw_rs_new_round
        if eco_on and rn >= 2:
            earned += pay(_i(eco.get("per_round")) + _i(eco.get("round_grow")) * rn)
        if ups and _i(mt.get("every_rounds")) >= 1 and rn % _i(mt.get("every_rounds")) == 0:
            tokens += _i(mt.get("per_rounds"))
        is_wave = bool(waves and rn >= _i(wv.get("first"), 1) and (rn - _i(wv.get("first"), 1)) % max(1, _i(wv.get("every"), 1)) == 0)
        n_boss, bhp, guessed, boss_name = 0, 0, False, ""
        zhp = zombie_hp(rn)
        if is_wave:
            wave_no += 1
            n_boss = max(1, _i(wv.get("boss_count"), 1) + _i(wv.get("boss_grow")) * (wave_no - 1))
            bid = wv["bosses"][(wave_no - 1) % len(wv["bosses"])]
            boss_name = (en.get(bid) or {}).get("name", bid)
            bhp, guessed = boss_health(en.get(bid), rn, _i(wv.get("hp_pct"), 100), players, zhp)
            earned += pay(tot["wave_refund"])
            ev.append("BOSS WAVE %d: %d x %s (%s%d HP)" % (wave_no, n_boss, boss_name, "~" if guessed else "", bhp))
        if len(pool) >= 3 and rn >= _i(pk.get("first"), 1) and (rn - _i(pk.get("first"), 1)) % max(1, _i(pk.get("every"), 1)) == 0:
            top = max(pool, key=lambda r: _i(r.get("weight"), 1))
            picks[top["stat"]] = picks.get(top["stat"], 0) + _i(top.get("value"))
            ev.append("PICK 1 OF 3 (e.g. %s)" % top.get("name"))
            recalc()
        # ---- the fight
        team = zombies_in_round(rn, players)
        kills = max(1, int(team / players))
        all_kills += kills
        base = gun_damage * diff
        pct = 100 + tot["damage_pct"]
        body, head = hit(base, pct), hit(base * headshot_mult, pct + tot["headshot_pct"])
        per_kill_shots = shots_for(zhp, body, head, share)
        b_body, b_head = hit(base, pct + tot["boss_damage_pct"]), hit(base * headshot_mult, pct + tot["boss_damage_pct"] + tot["headshot_pct"])
        my_boss_shots = int(n_boss * shots_for(bhp, b_body, b_head, share) / float(players)) if is_wave else 0
        k_pay = tot["kill_bonus"] + ((_i(eco.get("per_kill")) + _i(eco.get("per_kill_round")) * rn) if eco_on else 0)
        h_pay = _i(eco.get("per_headshot")) if eco_on else 0
        down = False
        left_k, left_h, left_b = kills, int(kills * share), my_boss_shots
        for s in range(STEPS):
            k = left_k // (STEPS - s)
            h = min(k, left_h // (STEPS - s))
            left_k, left_h = left_k - k, left_h - h
            b = 0
            if is_wave and s >= 1:                     # the first boss comes 3 seconds after the wave starts
                b = left_b // (STEPS - s)
                left_b -= b
            need = int((k * per_kill_shots + b) / aim)
            if cur == "ammo" and not endless:
                used += need
                money[0] -= need
            got = k * k_pay + h * h_pay
            stock = k * STOCK_KILL + h * STOCK_HEAD
            essence[0] += stock
            if cur == "points":
                got += stock
            elif convert:
                acc += stock
                got += int(acc / max(1, _i(eco.get("convert_per"), 10)))
                acc %= max(1, _i(eco.get("convert_per"), 10))
            if cur == "ammo" and tot["mag_topup"]:
                got += min(need, k * tot["mag_topup"])
            if money[0] < 1 and is_wave and wv.get("lose") == "down_if_broke" and cur != "points":
                down = True
            earned += pay(got)
            if cur == "points":
                essence[0] += got - stock
            if money[0] < 0:
                money[0] = 0
        frozen_out = is_wave and freeze and cur == "points" and wv.get("lose") == "down_if_broke"
        if frozen_out:
            down = True
        if is_wave:
            mine = n_boss / float(players)
            earned += pay(mine * (k_pay + (_i(eco.get("per_boss")) if eco_on else 0)))
            earned += pay(_i(wv.get("reward")))
            if ups:
                tokens += _i(mt.get("per_boss")) * n_boss + _i(mt.get("per_wave"))
        if refill and cur == "ammo" and cap() >= 1:
            pass                                       # the refill fills the gun up to what BO7 allows: not counted
        broke = money[0] < 1 and cur == "ammo" and not endless
        if down:
            ev.append("OUT OF %s -> DOWN" % ("POINTS (frozen)" if frozen_out else str(eco.get("label") or cur).upper()))
        elif broke:
            ev.append("OUT OF %s" % str(eco.get("label") or cur).upper())
        # ---- extra enemies of the card's rules
        if rules.get("bw_bf_hunt", 0) >= 1 and rn >= 5 and rn % 5 == 0:
            ev.append("HUNTER (%d HP)" % min(250000, int((4000 + 700 * rn) * (1 + 0.6 * (players - 1)))))
        if rules.get("bw_hero_assault", 0) >= 1 and rn >= _i(rules.get("bw_ha_villain_from"), 2):
            ev.append("VILLAIN (%d HP)" % int((_i(rules.get("bw_ha_villain_hp"), 4000) or 4000) * (1 + 0.35 * (players - 1))
                                              * (1 + 0.08 * (rn - 1))))
        # ---- the shop: a careful player keeps 40 percent
        bought = []
        can_buy = items and not (is_wave and frozen_out)
        while can_buy:
            keep = int(money[0] * 0.4)
            opts = [(price_fn(r["price"], r.get("curve"), _i(r.get("grow")), lv[id(r)]), i) for i, r in enumerate(items)
                    if lv[id(r)] < _i(r.get("max"), 1)]
            opts = [o for o in opts if o[0] <= money[0] - keep]
            if not opts:
                break
            p, i = min(opts)
            if p < 1:
                break
            money[0] -= p
            spent += p
            lv[id(items[i])] += 1
            recalc()
            bought.append("%s Lv%d" % (items[i].get("name"), lv[id(items[i])]))
        if items and not any(lv[id(r)] < _i(r.get("max"), 1) for r in items) and bought:
            ev.append("SHOP SOLD OUT")
        # ---- win
        won = False
        if ladder and not ladder_done and all_kills >= LADDER * ladder:
            ladder_done = True
            ev.append("GUN LADDER FINISHED (+10,000 points)")
            if cur == "points":
                earned += pay(10000)
        if goal and not goal_done:
            if (goal in GOAL_ROUND and rn >= GOAL_ROUND[goal]) or \
                    (goal in GOAL_ESSENCE and essence[0] * players >= GOAL_ESSENCE[goal]):
                goal_done = True
                ev.append("TEAM GOAL REACHED (+%d each)" % GOAL_PAY)
                if cur == "points":
                    earned += pay(GOAL_PAY)
                if ending:
                    won = True
                    ev.append("MATCH WON")
        rows.append({"round": rn, "kills": kills, "zombie_hp": zhp, "earned": earned, "ammo_used": used, "shop": spent,
                     "start": opened, "balance": money[0], "bought": ", ".join(bought), "events": "; ".join(ev), "tokens": tokens,
                     "wave": is_wave, "broke": broke or down, "down": down, "won": won, "wave_no": wave_no if is_wave else 0,
                     "bosses": n_boss, "boss_hp": bhp, "boss_guess": guessed, "boss_shots": my_boss_shots,
                     "shots_per_kill": per_kill_shots, "damage_x": round(diff * pct / 100.0, 2),
                     "headshot_x": round(diff * headshot_mult * (pct + tot["headshot_pct"]) / 100.0, 2),
                     "boss_x": round(diff * (pct + tot["boss_damage_pct"]) / 100.0, 2), "per_kill": k_pay, "cap": cap(),
                     "health": 100 + tot["max_health"]})
        if won:
            break
        rn += 1
        if rn > 255:
            break
    return rows


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0
    return int(f) if f == int(f) else f


def summary(rows, label="currency"):
    """what the table says, in a few plain lines"""
    if not rows:
        return ["Nothing to show."]
    out = []
    won = next((r for r in rows if r.get("won")), None)
    down = [r for r in rows if r.get("down")]
    dry = [r for r in rows if r.get("broke") and not r.get("down")]
    if won:
        out.append("WIN: the match ends in round %d." % won["round"])
    if down:
        out.append("LOSE: out of %s in the boss wave of round %s: this player goes down." % (
            label, ", ".join(str(r["round"]) for r in down[:6])))
    if dry:
        out.append("Runs dry outside a wave in round %s." % ", ".join(str(r["round"]) for r in dry[:6]))
    if not won and not down:
        out.append("Nobody wins or loses by a rule up to round %d." % rows[-1]["round"])
    buy = next((r for r in rows if r.get("bought")), None)
    if buy:
        out.append("First upgrade in round %d (%s)." % (buy["round"], buy["bought"].split(",")[0]))
    full = [r for r in rows if r.get("cap") and r["balance"] >= r["cap"]]
    if len(full) >= 3:
        out.append("The purse is full from round %d on: more income does nothing there." % full[0]["round"])
    hard = max(rows, key=lambda r: r.get("boss_shots", 0))
    if hard.get("boss_shots"):
        out.append("Hardest wave: round %d, %d x %d health = about %d hits for this player." % (
            hard["round"], hard["bosses"], hard["boss_hp"], hard["boss_shots"]))
    return out
