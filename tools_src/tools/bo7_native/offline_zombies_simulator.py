"""Blackwing Studio 4.1 — Offline 1-4 Player Zombies Simulator.

Provides a deterministic, headless offline simulator for CoD Zombies maps:
- Built-in presets for ``zm_theater`` (Kino der Toten), ``zm_factory`` (The Giant),
  and ``zm_tomb`` (Origins).
- Custom map support via ``bind_real_map_entities_to_config()`` when an entities
  JSON path is supplied.
- 1 to 4 simulated cooperative players (``num_players: 1..4``).
- Configurable difficulty (``easy``, ``normal``, ``hard``, ``veteran``) with
  round-based zombie HP scaling, movement speed scaling, barricades, buyable
  doors, power switch, perks, Pack-a-Punch, Mystery Box, player downs, and
  co-op revives.

HONESTY CONTRACT:
Every result returned by this module is explicitly marked:
    ``is_bo7_native: False``
    ``simulation_only: True``
    ``native_multiplayer_status: "RED"``
This simulator never launches BO7 and never claims native BO7 certification.
"""
from __future__ import annotations

import copy
import random
from dataclasses import asdict, dataclass, field
from typing import Any

from tools.bo7_native.universal_weapon_and_map_config import (
    DEFAULT_PERK_DEFINITIONS,
    WEAPON_DEFINITIONS,
    bind_real_map_entities_to_config,
    build_map_config,
)

HONEST_SIMULATION_FLAGS: dict[str, Any] = {
    "is_bo7_native": False,
    "simulation_only": True,
    "native_multiplayer_status": "RED",
}

DIFFICULTY_PROFILES: dict[str, dict[str, float]] = {
    "easy": {
        "hp_mult": 0.75,
        "speed_mult": 0.85,
        "damage_mult": 0.75,
        "spawn_count_mult": 0.8,
        "starting_points_mult": 1.5,
    },
    "normal": {
        "hp_mult": 1.0,
        "speed_mult": 1.0,
        "damage_mult": 1.0,
        "spawn_count_mult": 1.0,
        "starting_points_mult": 1.0,
    },
    "hard": {
        "hp_mult": 1.35,
        "speed_mult": 1.15,
        "damage_mult": 1.25,
        "spawn_count_mult": 1.25,
        "starting_points_mult": 0.85,
    },
    "veteran": {
        "hp_mult": 1.75,
        "speed_mult": 1.30,
        "damage_mult": 1.50,
        "spawn_count_mult": 1.5,
        "starting_points_mult": 0.75,
    },
}

SUPPORTED_MAP_PRESETS: dict[str, dict[str, Any]] = {
    "zm_theater": {
        "display_name": "Kino der Toten",
        "wonder_weapon": "thundergun",
        "doors": [
            {"door_id": "lobby_upper", "name": "Upper Lobby Door", "cost": 750},
            {"door_id": "foyer_stage", "name": "Foyer to Stage", "cost": 1250},
            {"door_id": "alley_gate", "name": "Alleyway Gate", "cost": 1000},
        ],
        "barricades": ["lobby_west", "lobby_east", "stage_left", "stage_right"],
        "perks": ["quick_revive", "juggernog", "speed_cola", "double_tap"],
    },
    "zm_factory": {
        "display_name": "The Giant",
        "wonder_weapon": "wunderwaffe_dg2",
        "doors": [
            {"door_id": "courtyard_west", "name": "West Courtyard Door", "cost": 750},
            {"door_id": "courtyard_east", "name": "East Courtyard Door", "cost": 750},
            {"door_id": "bridge_gate", "name": "Mainframe Bridge Gate", "cost": 1250},
        ],
        "barricades": ["spawn_north", "spawn_south", "teleporter_a", "teleporter_b"],
        "perks": ["quick_revive", "juggernog", "speed_cola", "double_tap"],
    },
    "zm_tomb": {
        "display_name": "Origins",
        "wonder_weapon": "staff_of_ice",
        "doors": [
            {"door_id": "gen1_gate", "name": "Generator 1 Gate", "cost": 750},
            {"door_id": "no_mans_land", "name": "No Man's Land Gate", "cost": 1250},
            {"door_id": "excavation_site", "name": "Excavation Site", "cost": 1500},
        ],
        "barricades": ["gen1_window", "trench_west", "trench_east", "church_door"],
        "perks": ["quick_revive", "juggernog", "speed_cola", "double_tap"],
    },
}


@dataclass
class Barricade:
    barricade_id: str
    boards: int = 6
    max_boards: int = 6


@dataclass
class BuyableDoor:
    door_id: str
    name: str
    cost: int
    opened: bool = False
    opened_by: int | None = None
    requires_power: bool = False


@dataclass
class SimulatedZombie:
    zombie_id: int
    round_number: int
    health: float
    max_health: float
    speed: float
    damage: float
    alive: bool = True
    barricade_id: str | None = None
    barricade_breached: bool = False


@dataclass
class SimulatedPlayer:
    player_id: int
    name: str
    points: int
    health: float = 100.0
    max_health: float = 100.0
    state: str = "alive"  # alive | downed | dead
    bleedout_timer: float = 0.0
    weapons: list[dict[str, Any]] = field(default_factory=list)
    active_weapon_idx: int = 0
    perks: list[str] = field(default_factory=list)
    kills: int = 0
    downs: int = 0
    revives_given: int = 0
    revives_received: int = 0
    doors_opened: int = 0
    barricades_repaired: int = 0
    box_rolls: int = 0
    pap_upgrades: int = 0

    @property
    def active_weapon(self) -> dict[str, Any]:
        return self.weapons[self.active_weapon_idx]


class OfflineZombiesSimulator:
    """Headless 1-4 player offline Zombies gameplay simulator."""

    def __init__(
        self,
        map_name: str = "zm_theater",
        num_players: int = 1,
        difficulty: str = "normal",
        entities_json_path: str | None = None,
        seed: int = 42,
        starting_points: int | None = None,
    ) -> None:
        if not isinstance(num_players, int) or not (1 <= num_players <= 4):
            raise ValueError(f"num_players must be an integer between 1 and 4, got {num_players!r}")
        diff_key = str(difficulty).strip().lower()
        if diff_key not in DIFFICULTY_PROFILES:
            raise ValueError(
                f"Unsupported difficulty {difficulty!r}; expected one of {sorted(DIFFICULTY_PROFILES)}"
            )

        self.map_name = map_name
        self.num_players = num_players
        self.difficulty = diff_key
        self.difficulty_profile = copy.deepcopy(DIFFICULTY_PROFILES[diff_key])
        self._rng = random.Random(seed)

        # Build map config, binding real map entities when provided.
        if entities_json_path is not None:
            self.map_config = bind_real_map_entities_to_config(
                map_name=map_name,
                entities_json_path=entities_json_path,
            )
        else:
            self.map_config = build_map_config(map_name=map_name)

        preset = SUPPORTED_MAP_PRESETS.get(map_name)
        self.map_display_name = preset["display_name"] if preset else map_name

        # Initialize economy & definitions.
        self.weapons_catalog = copy.deepcopy(self.map_config.get("weapons", WEAPON_DEFINITIONS))
        self.perks_catalog = copy.deepcopy(self.map_config.get("perks", DEFAULT_PERK_DEFINITIONS))
        self.mystery_box_cost = int(self.map_config.get("mystery_box_cost", 950))
        self.pack_a_punch_cost = int(self.map_config.get("pack_a_punch_cost", 5000))

        base_points = int(starting_points) if starting_points is not None else 500
        scaled_points = int(round(base_points * self.difficulty_profile["starting_points_mult"]))

        # Initialize 1-4 players.
        starter_weapon_id = "m1911"
        self.players: dict[int, SimulatedPlayer] = {}
        for idx in range(1, num_players + 1):
            self.players[idx] = SimulatedPlayer(
                player_id=idx,
                name=f"Player_{idx}",
                points=scaled_points,
                weapons=[self._make_weapon_instance(starter_weapon_id)],
            )

        # Initialize doors, barricades, and map state.
        self.doors: dict[str, BuyableDoor] = {}
        self._init_doors(preset)
        self.barricades: dict[str, Barricade] = {}
        self._init_barricades(preset)

        self.power_on: bool = False
        self.current_round: int = 0
        self.zombies: dict[int, SimulatedZombie] = {}
        self._next_zombie_id: int = 1
        self.round_summaries: list[dict[str, Any]] = []
        self.event_log: list[dict[str, Any]] = []

    def _make_weapon_instance(self, weapon_id: str) -> dict[str, Any]:
        defn = self.weapons_catalog.get(weapon_id) or WEAPON_DEFINITIONS["m1911"]
        return {
            "id": defn["id"],
            "name": defn["name"],
            "damage": float(defn["damage"]),
            "clip": int(defn["clip"]),
            "reserve": int(defn["reserve"]),
            "pap_name": defn["pap_name"],
            "pap_damage_mult": float(defn["pap_damage_mult"]),
            "pap_level": 0,
        }

    def _init_doors(self, preset: dict[str, Any] | None) -> None:
        bound_entities = self.map_config.get("map_entities") or {}
        bound_doors = bound_entities.get("doors") or []
        if bound_doors:
            for idx, ent in enumerate(bound_doors, start=1):
                door_id = ent.get("targetname") or f"bound_door_{idx}"
                if door_id in self.doors:
                    door_id = f"{door_id}_{idx}"
                self.doors[door_id] = BuyableDoor(
                    door_id=door_id,
                    name=ent.get("targetname") or f"Bound Door {idx}",
                    cost=750 + (idx - 1) * 250,
                )
            return

        if preset:
            for d in preset["doors"]:
                self.doors[d["door_id"]] = BuyableDoor(
                    door_id=d["door_id"],
                    name=d["name"],
                    cost=int(d["cost"]),
                )
        else:
            self.doors["custom_door_1"] = BuyableDoor(
                door_id="custom_door_1", name="Main Gate", cost=750
            )
            self.doors["custom_door_2"] = BuyableDoor(
                door_id="custom_door_2", name="Power Room Door", cost=1250
            )

    def _init_barricades(self, preset: dict[str, Any] | None) -> None:
        bound_entities = self.map_config.get("map_entities") or {}
        bound_spawners = bound_entities.get("zombie_spawners") or []
        if bound_spawners:
            for idx, _ in enumerate(bound_spawners[:6], start=1):
                bid = f"spawner_barricade_{idx}"
                self.barricades[bid] = Barricade(barricade_id=bid)
            return

        barricade_ids = preset["barricades"] if preset else ["barricade_1", "barricade_2"]
        for bid in barricade_ids:
            self.barricades[bid] = Barricade(barricade_id=bid)

    def _with_honest_flags(self, payload: dict[str, Any]) -> dict[str, Any]:
        result = dict(payload)
        result.update(HONEST_SIMULATION_FLAGS)
        return result

    def _log(self, event_type: str, **details: Any) -> None:
        entry = {"round": self.current_round, "event": event_type, **details}
        self.event_log.append(entry)

    # ------------------------------------------------------------------
    # Scaling formulas
    # ------------------------------------------------------------------

    def zombie_hp_for_round(self, round_number: int) -> float:
        r = max(1, int(round_number))
        if r <= 9:
            base_hp = 150.0 + (r - 1) * 100.0
        else:
            base_hp = 950.0 * (1.1 ** (r - 9))
        return round(base_hp * self.difficulty_profile["hp_mult"], 2)

    def zombie_speed_for_round(self, round_number: int) -> float:
        r = max(1, int(round_number))
        # Scales smoothly from 1.8 m/s (walker) up to 5.5 m/s (sprinter)
        base_speed = min(5.5, 1.8 + (r - 1) * 0.45)
        return round(base_speed * self.difficulty_profile["speed_mult"], 3)

    def zombie_count_for_round(self, round_number: int) -> int:
        r = max(1, int(round_number))
        base_count = 6 + (r - 1) * 3 + (self.num_players - 1) * (2 + r)
        scaled = int(round(base_count * self.difficulty_profile["spawn_count_mult"]))
        return max(4, scaled)

    # ------------------------------------------------------------------
    # Core gameplay actions
    # ------------------------------------------------------------------

    def start_round(self, round_number: int | None = None) -> dict[str, Any]:
        self.current_round = int(round_number) if round_number is not None else self.current_round + 1
        count = self.zombie_count_for_round(self.current_round)
        hp = self.zombie_hp_for_round(self.current_round)
        speed = self.zombie_speed_for_round(self.current_round)
        damage = round(45.0 * self.difficulty_profile["damage_mult"], 2)

        self.zombies.clear()
        barricade_ids = list(self.barricades.keys())
        for i in range(count):
            zid = self._next_zombie_id
            self._next_zombie_id += 1
            bid = barricade_ids[i % len(barricade_ids)] if barricade_ids else None
            self.zombies[zid] = SimulatedZombie(
                zombie_id=zid,
                round_number=self.current_round,
                health=hp,
                max_health=hp,
                speed=speed,
                damage=damage,
                barricade_id=bid,
            )

        self._log("round_start", count=count, zombie_hp=hp, zombie_speed=speed)
        return self._with_honest_flags(
            {
                "round": self.current_round,
                "zombies_spawned": count,
                "zombie_hp": hp,
                "zombie_speed": speed,
                "zombie_damage": damage,
            }
        )

    def damage_barricade(self, barricade_id: str, boards: int = 1) -> dict[str, Any]:
        barricade = self.barricades[barricade_id]
        barricade.boards = max(0, barricade.boards - int(boards))
        breached = barricade.boards == 0
        self._log("barricade_damaged", barricade_id=barricade_id, boards=barricade.boards, breached=breached)
        return self._with_honest_flags(
            {"barricade_id": barricade_id, "boards": barricade.boards, "breached": breached}
        )

    def repair_barricade(self, player_id: int, barricade_id: str) -> dict[str, Any]:
        player = self.players[player_id]
        barricade = self.barricades[barricade_id]
        if player.state != "alive":
            return self._with_honest_flags({"ok": False, "reason": "player_not_alive"})
        if barricade.boards >= barricade.max_boards:
            return self._with_honest_flags({"ok": False, "reason": "already_full"})
        barricade.boards += 1
        player.points += 10
        player.barricades_repaired += 1
        self._log("barricade_repaired", player_id=player_id, barricade_id=barricade_id, boards=barricade.boards)
        return self._with_honest_flags(
            {"ok": True, "barricade_id": barricade_id, "boards": barricade.boards, "points": player.points}
        )

    def buy_door(self, player_id: int, door_id: str) -> dict[str, Any]:
        player = self.players[player_id]
        door = self.doors[door_id]
        if player.state != "alive":
            return self._with_honest_flags({"ok": False, "reason": "player_not_alive"})
        if door.opened:
            return self._with_honest_flags({"ok": False, "reason": "already_opened"})
        if door.requires_power and not self.power_on:
            return self._with_honest_flags({"ok": False, "reason": "power_required"})
        if player.points < door.cost:
            return self._with_honest_flags({"ok": False, "reason": "insufficient_points"})

        player.points -= door.cost
        door.opened = True
        door.opened_by = player_id
        player.doors_opened += 1
        self._log("door_opened", player_id=player_id, door_id=door_id, cost=door.cost)
        return self._with_honest_flags({"ok": True, "door_id": door_id, "points": player.points})

    def activate_power(self, player_id: int) -> dict[str, Any]:
        player = self.players[player_id]
        if player.state != "alive":
            return self._with_honest_flags({"ok": False, "reason": "player_not_alive"})
        if self.power_on:
            return self._with_honest_flags({"ok": True, "already_on": True})
        self.power_on = True
        self._log("power_activated", player_id=player_id)
        return self._with_honest_flags({"ok": True, "power_on": True, "player_id": player_id})

    def buy_perk(self, player_id: int, perk_id: str) -> dict[str, Any]:
        player = self.players[player_id]
        if player.state != "alive":
            return self._with_honest_flags({"ok": False, "reason": "player_not_alive"})
        if perk_id not in self.perks_catalog:
            return self._with_honest_flags({"ok": False, "reason": "unknown_perk"})
        if perk_id in player.perks:
            return self._with_honest_flags({"ok": False, "reason": "already_owned"})
        # Solo Quick Revive can be bought without power; all other perks require power.
        if not self.power_on and not (perk_id == "quick_revive" and self.num_players == 1):
            return self._with_honest_flags({"ok": False, "reason": "power_required"})

        perk_def = self.perks_catalog[perk_id]
        cost = 500 if (perk_id == "quick_revive" and self.num_players == 1) else int(perk_def["cost"])
        if player.points < cost:
            return self._with_honest_flags({"ok": False, "reason": "insufficient_points"})

        player.points -= cost
        player.perks.append(perk_id)
        if perk_id == "juggernog":
            player.max_health = float(perk_def.get("max_health", 250.0))
            player.health = player.max_health
        self._log("perk_purchased", player_id=player_id, perk_id=perk_id, cost=cost)
        return self._with_honest_flags(
            {"ok": True, "perk_id": perk_id, "cost": cost, "points": player.points, "perks": list(player.perks)}
        )

    def use_mystery_box(self, player_id: int) -> dict[str, Any]:
        player = self.players[player_id]
        if player.state != "alive":
            return self._with_honest_flags({"ok": False, "reason": "player_not_alive"})
        if player.points < self.mystery_box_cost:
            return self._with_honest_flags({"ok": False, "reason": "insufficient_points"})

        player.points -= self.mystery_box_cost
        weapon_ids = list(self.weapons_catalog.keys())
        weights = [int(self.weapons_catalog[w].get("box_weight", 10)) for w in weapon_ids]
        rolled_id = self._rng.choices(weapon_ids, weights=weights, k=1)[0]
        new_weapon = self._make_weapon_instance(rolled_id)

        if len(player.weapons) < 2:
            player.weapons.append(new_weapon)
            player.active_weapon_idx = len(player.weapons) - 1
        else:
            player.weapons[player.active_weapon_idx] = new_weapon

        player.box_rolls += 1
        self._log("mystery_box_roll", player_id=player_id, weapon_id=rolled_id)
        return self._with_honest_flags(
            {"ok": True, "weapon": copy.deepcopy(new_weapon), "points": player.points}
        )

    def pack_a_punch(self, player_id: int) -> dict[str, Any]:
        player = self.players[player_id]
        if player.state != "alive":
            return self._with_honest_flags({"ok": False, "reason": "player_not_alive"})
        if not self.power_on:
            return self._with_honest_flags({"ok": False, "reason": "power_required"})
        if player.points < self.pack_a_punch_cost:
            return self._with_honest_flags({"ok": False, "reason": "insufficient_points"})

        weapon = player.active_weapon
        player.points -= self.pack_a_punch_cost
        weapon["pap_level"] = int(weapon.get("pap_level", 0)) + 1
        weapon["damage"] = round(weapon["damage"] * float(weapon.get("pap_damage_mult", 2.0)), 2)
        weapon["name"] = weapon.get("pap_name", f"{weapon['name']} PaP")
        player.pap_upgrades += 1
        self._log(
            "pack_a_punch",
            player_id=player_id,
            weapon_id=weapon["id"],
            pap_name=weapon["name"],
            pap_level=weapon["pap_level"],
        )
        return self._with_honest_flags(
            {"ok": True, "weapon": copy.deepcopy(weapon), "points": player.points}
        )

    def down_player(self, player_id: int) -> dict[str, Any]:
        player = self.players[player_id]
        if player.state != "alive":
            return self._with_honest_flags({"ok": False, "reason": "already_down_or_dead"})
        player.state = "downed"
        player.health = 0.0
        player.bleedout_timer = 45.0
        player.downs += 1
        had_quick_revive = "quick_revive" in player.perks
        player.perks.clear()
        player.max_health = 100.0
        self._log("player_downed", player_id=player_id, had_quick_revive=had_quick_revive)
        return self._with_honest_flags(
            {
                "ok": True,
                "player_id": player_id,
                "state": player.state,
                "downs": player.downs,
                "had_quick_revive": had_quick_revive,
            }
        )

    def revive_player(self, reviver_id: int, target_id: int) -> dict[str, Any]:
        reviver = self.players[reviver_id]
        target = self.players[target_id]
        if target.state != "downed":
            return self._with_honest_flags({"ok": False, "reason": "target_not_downed"})
        if reviver_id != target_id and reviver.state != "alive":
            return self._with_honest_flags({"ok": False, "reason": "reviver_not_alive"})

        target.state = "alive"
        target.health = target.max_health
        target.bleedout_timer = 0.0
        target.revives_received += 1
        reviver.revives_given += 1
        self._log("player_revived", reviver_id=reviver_id, target_id=target_id)
        return self._with_honest_flags(
            {
                "ok": True,
                "reviver_id": reviver_id,
                "target_id": target_id,
                "target_state": target.state,
            }
        )

    def kill_zombie(self, player_id: int, zombie_id: int, headshot: bool = False) -> dict[str, Any]:
        player = self.players[player_id]
        zombie = self.zombies[zombie_id]
        if not zombie.alive:
            return self._with_honest_flags({"ok": False, "reason": "already_dead"})
        if player.state != "alive":
            return self._with_honest_flags({"ok": False, "reason": "player_not_alive"})

        zombie.alive = False
        zombie.health = 0.0
        points_earned = 100 if headshot else 60
        player.points += points_earned
        player.kills += 1
        return self._with_honest_flags(
            {
                "ok": True,
                "player_id": player_id,
                "zombie_id": zombie_id,
                "points_earned": points_earned,
                "points": player.points,
            }
        )

    # ------------------------------------------------------------------
    # High-level round & multi-round simulation
    # ------------------------------------------------------------------

    def simulate_round(self, round_number: int | None = None, auto_actions: bool = True) -> dict[str, Any]:
        start_info = self.start_round(round_number=round_number)
        round_kills = 0
        round_downs = 0
        round_revives = 0

        # Zombies damage barricades and breach; alive players repair one board each.
        for bid in list(self.barricades.keys()):
            self.damage_barricade(bid, boards=2)
        if auto_actions:
            barricade_ids = list(self.barricades.keys())
            for pid, player in self.players.items():
                if player.state == "alive" and barricade_ids:
                    self.repair_barricade(pid, barricade_ids[(pid - 1) % len(barricade_ids)])

        # Simulate combat: distribute kills across alive players.
        alive_ids = [pid for pid, p in self.players.items() if p.state == "alive"]
        for idx, zid in enumerate(list(self.zombies.keys())):
            if not alive_ids:
                break
            killer_id = alive_ids[idx % len(alive_ids)]
            headshot = (idx % 3 == 0)
            res = self.kill_zombie(killer_id, zid, headshot=headshot)
            if res.get("ok"):
                round_kills += 1

        # Simulate co-op down & revive on even rounds when 2+ players are active.
        if auto_actions and self.num_players >= 2 and self.current_round % 2 == 0:
            victim_id = self.num_players
            reviver_id = 1
            down_res = self.down_player(victim_id)
            if down_res.get("ok"):
                round_downs += 1
                rev_res = self.revive_player(reviver_id, victim_id)
                if rev_res.get("ok"):
                    round_revives += 1

        # Auto-progression: buy doors, activate power, buy perks, roll box, Pack-a-Punch.
        if auto_actions:
            for pid, player in self.players.items():
                if player.state != "alive":
                    continue
                for door in self.doors.values():
                    if not door.opened and player.points >= door.cost:
                        self.buy_door(pid, door.door_id)
                        break
                if not self.power_on and any(d.opened for d in self.doors.values()):
                    self.activate_power(pid)
                if self.power_on:
                    for perk_id in ("juggernog", "speed_cola", "double_tap", "quick_revive"):
                        if perk_id not in player.perks:
                            if self.buy_perk(pid, perk_id).get("ok"):
                                break
                    if player.box_rolls == 0 and player.points >= self.mystery_box_cost:
                        self.use_mystery_box(pid)
                    if player.pap_upgrades == 0 and player.points >= self.pack_a_punch_cost:
                        self.pack_a_punch(pid)

        summary = self._with_honest_flags(
            {
                "round": self.current_round,
                "zombies_spawned": start_info["zombies_spawned"],
                "zombie_hp": start_info["zombie_hp"],
                "zombie_speed": start_info["zombie_speed"],
                "kills": round_kills,
                "downs": round_downs,
                "revives": round_revives,
                "power_on": self.power_on,
                "doors_opened": sum(1 for d in self.doors.values() if d.opened),
                "total_doors": len(self.doors),
            }
        )
        self.round_summaries.append(summary)
        return summary

    def run_simulation(self, rounds: int = 5, auto_actions: bool = True) -> dict[str, Any]:
        for _ in range(int(rounds)):
            self.simulate_round(auto_actions=auto_actions)

        return self._with_honest_flags(
            {
                "map_name": self.map_name,
                "map_display_name": self.map_display_name,
                "num_players": self.num_players,
                "difficulty": self.difficulty,
                "rounds_completed": self.current_round,
                "power_on": self.power_on,
                "doors_opened": sum(1 for d in self.doors.values() if d.opened),
                "total_doors": len(self.doors),
                "total_kills": sum(p.kills for p in self.players.values()),
                "total_downs": sum(p.downs for p in self.players.values()),
                "total_revives": sum(p.revives_given for p in self.players.values()),
                "players": [asdict(p) for p in self.players.values()],
                "round_summaries": list(self.round_summaries),
                "entity_binding_source": self.map_config.get("entity_binding_source"),
                "entity_counts": self.map_config.get("entity_counts", {}),
            }
        )
