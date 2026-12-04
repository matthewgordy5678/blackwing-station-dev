"""Blackwing Quest Engine (main pc helper QUEST ENGINE, 12-03): reusable quest state machines.

Supports:
- Sequential objectives (linear chain)
- Parallel objectives (multiple at once, all must complete)
- Conditional objectives (unlock when conditions met)
- Hidden objectives (revealed on discovery)
- Item collection (souls, parts, codes, relics)
- Puzzle solving (sequence, pattern, code entry)
- Timed challenges (survive, complete within time)
- Rituals (multi-step interactions at specific locations)
- Boss encounters (phases, abilities, adds)
- Quest rewards (points, perks, wonder weapons, secret rooms)
- Secret room unlocking (doors, walls, teleporters)
- Multiplayer synchronization (shared progress, per-player contributions)
- Failure recovery (retry, alternate paths, partial progress)
- Saveable quest definitions (JSON + GSC runtime tables)

Architecture:
- Quest definition (JSON): steps, conditions, rewards, metadata
- Quest compiler (Python): validates, topologically sorts, generates GSC tables
- Quest runtime (GSC): state machine, progress tracking, multiplayer sync
- Quest builder (GUI): visual editor for quest graphs
"""

import argparse
import json
import os
import sys
from dataclasses import dataclass, field
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
PROTO = os.path.dirname(HERE)
if HERE not in sys.path:
    sys.path.insert(0, HERE)

try:
    import ee_core as EE
except Exception:
    EE = None

TRIGGERS = {
    "interact": "Hold USE near the spot",
    "shoot": "Shoot at the spot",
    "kill": "Kill N enemies in radius",
    "collect": "Walk over to pick up",
    "survive": "Stay alive for N seconds",
    "round": "Reach round N",
    "auto": "Finishes after N seconds",
    "boss": "Boss fight phase",
    "song": "Song Easter egg played",
    "relic": "Relic trial completed",
    "puzzle": "Solve a puzzle (code, sequence, pattern)",
    "ritual": "Multi-step interaction at location",
    "escort": "Escort an entity to location",
    "defend": "Defend a location for N seconds",
    "activate": "Activate N objects in order/simultaneously",
    "find": "Discover a hidden location/item",
    "input": "Enter a code/sequence",
    "knife": "Knife the object",
}

REWARDS = {
    "none": "Nothing",
    "points": "Essence to all players",
    "powerup": "Power-up drop at spot",
    "perk": "Random free perk for all players",
    "text": "Message only",
    "wonder": "Wonder weapon for all players",
    "weapon": "Specific weapon for all players",
    "upgrade": "Weapon upgrade for all players",
    "secret_room": "Unlock a secret room/area",
    "door": "Open a specific door",
    "trap": "Activate a trap",
    "spawn": "Spawn enemies/items",
    "modifier": "Apply a game modifier (infection, speed, etc.)",
    "checkpoint": "Set a quest checkpoint (save progress)",
    "unlock": "Unlock a permanent upgrade/perk/weapon",
}

CONDITIONS = {
    "always": "Always true",
    "step_complete": "Previous step(s) complete",
    "all_players_alive": "All players alive",
    "any_player_alive": "At least one player alive",
    "round_at_least": "Current round >= N",
    "round_exact": "Current round == N",
    "time_of_day": "In-game time (not implemented)",
    "player_has_item": "Player has specific item",
    "player_has_perk": "Player has specific perk",
    "player_has_weapon": "Player has specific weapon",
    "quest_var_eq": "Quest variable equals value (format: quest_var_eq:var_name:value)",
    "quest_var_ge": "Quest variable >= value (format: quest_var_ge:var_name:value)",
    "quest_var_le": "Quest variable <= value (format: quest_var_le:var_name:value)",
    "global_flag": "Global flag is set",
    "door_open": "Specific door is open",
    "power_on": "Power is on",
    "pack_a_punch_open": "Pack-a-Punch is open",
    "all_souls_collected": "All souls collected in this quest",
    "ritual_complete": "Specific ritual step complete",
}

OBJECTIVE_TYPES = {
    "sequential": "Complete in order (default chain)",
    "parallel": "All objectives active at once, all must complete",
    "conditional": "Unlocks when conditions met, then becomes sequential/parallel",
    "hidden": "Not shown until discovered (revealed by another step)",
    "optional": "Not required for quest completion, gives bonus reward",
    "timed": "Must complete within time limit after activation",
    "repeatable": "Can be completed multiple times for rewards",
    "branching": "Choice between multiple paths (only one can be taken)",
}


@dataclass
class QuestStep:
    """A single quest step/objective."""
    id: str
    name: str
    title: str = ""
    hint: str = ""
    trigger: str = "interact"
    pos: list = field(default_factory=lambda: [0.0, 0.0, 0.0])
    radius: int = 80
    count: int = 1
    seconds: int = 0
    item: str = ""
    colour: str = "yellow"
    reward: dict = field(default_factory=lambda: {"kind": "none", "value": ""})
    next: str = ""
    marker: bool = True
    objective_type: str = "sequential"
    requires: list = field(default_factory=list)  # step IDs that must complete first
    conditions: list = field(default_factory=list)  # additional unlock conditions
    hidden: bool = False
    optional: bool = False
    timed: int = 0  # seconds to complete after activation, 0 = no limit
    parallel_group: str = ""  # for parallel objectives
    on_complete: list = field(default_factory=list)  # actions to run on completion
    on_fail: list = field(default_factory=list)  # actions on failure/timeout
    metadata: dict = field(default_factory=dict)


@dataclass
class QuestDefinition:
    """Complete quest definition."""
    version: int = 1
    id: str = ""
    name: str = ""
    map: str = ""
    map_title: str = ""
    frame: dict = field(default_factory=dict)
    start_text: str = ""
    end_text: str = ""
    reward: dict = field(default_factory=lambda: {"kind": "none", "value": ""})
    steps: list = field(default_factory=list)
    boss: dict = field(default_factory=dict)
    songs: list = field(default_factory=list)
    co_op: dict = field(default_factory=dict)  # co-op settings
    new_game_plus: dict = field(default_factory=dict)
    variables: dict = field(default_factory=dict)  # quest variables for conditions
    metadata: dict = field(default_factory=dict)


class QuestEngine:
    """Core quest engine: validation, compilation, GSC generation."""

    def __init__(self):
        self.quests_dir = os.path.join(PROTO, "data", "quests")
        self.runtime_dir = os.path.join(PROTO, "data", "quests_runtime")
        os.makedirs(self.quests_dir, exist_ok=True)
        os.makedirs(self.runtime_dir, exist_ok=True)

    def validate(self, quest: QuestDefinition) -> list:
        """Validate quest definition. Returns list of issues."""
        issues = []

        if not quest.id:
            issues.append("Quest missing id")
        if not quest.name:
            issues.append("Quest missing name")
        if not quest.map:
            issues.append("Quest missing map")

        step_ids = set()
        for i, step in enumerate(quest.steps):
            if not step.id:
                issues.append(f"Step {i}: missing id")
            elif step.id in step_ids:
                issues.append(f"Step {step.id}: duplicate id")
            step_ids.add(step.id)

            if step.trigger not in TRIGGERS:
                issues.append(f"Step {step.id}: unknown trigger '{step.trigger}'")

            if step.reward.get("kind") not in REWARDS:
                issues.append(f"Step {step.id}: unknown reward kind '{step.reward.get('kind')}'")

            for req in step.requires:
                if req not in step_ids and req not in ["start"]:
                    issues.append(f"Step {step.id}: requires unknown step '{req}'")

            for cond in step.conditions:
                cond_base = cond.split(":")[0]
                if cond_base not in CONDITIONS:
                    issues.append(f"Step {step.id}: unknown condition '{cond}' (base: '{cond_base}')")

            if step.objective_type not in OBJECTIVE_TYPES:
                issues.append(f"Step {step.id}: unknown objective_type '{step.objective_type}'")

            if step.parallel_group and step.objective_type != "parallel":
                issues.append(f"Step {step.id}: parallel_group set but objective_type is not 'parallel'")

        # Check for cycles in sequential dependencies
        if self._has_cycles(quest.steps):
            issues.append("Quest has circular dependencies in step requires")

        # Check parallel groups
        parallel_groups = {}
        for step in quest.steps:
            if step.parallel_group:
                parallel_groups.setdefault(step.parallel_group, []).append(step.id)

        for group, steps in parallel_groups.items():
            if len(steps) < 2:
                issues.append(f"Parallel group '{group}' has only one step")

        return issues

    def _has_cycles(self, steps: list) -> bool:
        """Detect cycles in step dependencies."""
        step_map = {s.id: s for s in steps}
        visited = set()
        rec_stack = set()

        def dfs(step_id):
            if step_id in rec_stack:
                return True
            if step_id in visited:
                return False
            visited.add(step_id)
            rec_stack.add(step_id)
            step = step_map.get(step_id)
            if step:
                for req in step.requires:
                    if req != "start" and dfs(req):
                        return True
            rec_stack.remove(step_id)
            return False

        for step in steps:
            if dfs(step.id):
                return True
        return False

    def topological_order(self, quest: QuestDefinition) -> list:
        """Return steps in topological order for execution."""
        step_map = {s.id: s for s in quest.steps}
        in_degree = {s.id: 0 for s in quest.steps}
        for s in quest.steps:
            for req in s.requires:
                if req != "start" and req in in_degree:
                    in_degree[s.id] += 1

        from collections import deque
        queue = deque([sid for sid, deg in in_degree.items() if deg == 0])
        order = []
        while queue:
            sid = queue.popleft()
            order.append(sid)
            step = step_map[sid]
            # Find steps that depend on this one
            for other in quest.steps:
                if sid in other.requires:
                    in_degree[other.id] -= 1
                    if in_degree[other.id] == 0:
                        queue.append(other.id)

        if len(order) != len(quest.steps):
            return []  # cycle
        return order

    def to_ee_maker(self, quest: QuestDefinition) -> dict:
        """Convert quest definition to EE Maker format."""
        ee = {
            "version": quest.version,
            "id": quest.id,
            "name": quest.name,
            "map": quest.map,
            "map_title": quest.map_title,
            "frame": quest.frame,
            "start_text": quest.start_text,
            "end_text": quest.end_text,
            "reward": quest.reward,
            "steps": [],
            "boss": quest.boss,
            "songs": quest.songs,
        }

        for step in quest.steps:
            ee_step = {
                "id": step.id,
                "name": step.name,
                "hint": step.hint,
                "trigger": step.trigger,
                "pos": step.pos,
                "radius": step.radius,
                "count": step.count,
                "seconds": step.seconds,
                "item": step.item,
                "needs": ",".join(step.requires) if step.requires else "",
                "colour": step.colour,
                "reward": step.reward,
                "next": step.next,
                "marker": step.marker,
            }
            # Add custom fields for quest engine
            if step.objective_type != "sequential":
                ee_step["objective_type"] = step.objective_type
            if step.parallel_group:
                ee_step["parallel_group"] = step.parallel_group
            if step.hidden:
                ee_step["hidden"] = True
            if step.optional:
                ee_step["optional"] = True
            if step.timed:
                ee_step["timed"] = step.timed
            if step.conditions:
                ee_step["conditions"] = step.conditions
            if step.on_complete:
                ee_step["on_complete"] = step.on_complete
            if step.on_fail:
                ee_step["on_fail"] = step.on_fail
            if step.metadata:
                ee_step["metadata"] = step.metadata

            ee["steps"].append(ee_step)

        return ee

    def from_ee_maker(self, ee: dict) -> QuestDefinition:
        """Convert EE Maker format to quest definition."""
        steps = []
        for s in ee.get("steps", []):
            step = QuestStep(
                id=s.get("id", ""),
                name=s.get("name", ""),
                title=s.get("title", ""),
                hint=s.get("hint", ""),
                trigger=s.get("trigger", "interact"),
                pos=s.get("pos", [0.0, 0.0, 0.0]),
                radius=s.get("radius", 80),
                count=s.get("count", 1),
                seconds=s.get("seconds", 0),
                item=s.get("item", ""),
                colour=s.get("colour", "yellow"),
                reward=s.get("reward", {"kind": "none", "value": ""}),
                next=s.get("next", ""),
                marker=s.get("marker", True),
                objective_type=s.get("objective_type", "sequential"),
                requires=s.get("needs", "").split(",") if s.get("needs") else [],
                hidden=s.get("hidden", False),
                optional=s.get("optional", False),
                timed=s.get("timed", 0),
                parallel_group=s.get("parallel_group", ""),
                conditions=s.get("conditions", []),
                on_complete=s.get("on_complete", []),
                on_fail=s.get("on_fail", []),
                metadata=s.get("metadata", {}),
            )
            steps.append(step)

        return QuestDefinition(
            version=ee.get("version", 1),
            id=ee.get("id", ""),
            name=ee.get("name", ""),
            map=ee.get("map", ""),
            map_title=ee.get("map_title", ""),
            frame=ee.get("frame", {}),
            start_text=ee.get("start_text", ""),
            end_text=ee.get("end_text", ""),
            reward=ee.get("reward", {"kind": "none", "value": ""}),
            steps=steps,
            boss=ee.get("boss", {}),
            songs=ee.get("songs", []),
        )

    def save(self, quest: QuestDefinition, path: str = None) -> str:
        """Save quest definition to JSON."""
        if path is None:
            path = os.path.join(self.quests_dir, f"{quest.id}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self._quest_to_dict(quest), f, indent=2)
            f.write("\n")
        return path

    def load(self, quest_id: str) -> QuestDefinition:
        """Load quest definition from JSON."""
        path = os.path.join(self.quests_dir, f"{quest_id}.json")
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Quest {quest_id} not found at {path}")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return self._dict_to_quest(data)

    def _quest_to_dict(self, quest: QuestDefinition) -> dict:
        return {
            "version": quest.version,
            "id": quest.id,
            "name": quest.name,
            "map": quest.map,
            "map_title": quest.map_title,
            "frame": quest.frame,
            "start_text": quest.start_text,
            "end_text": quest.end_text,
            "reward": quest.reward,
            "steps": [self._step_to_dict(s) for s in quest.steps],
            "boss": quest.boss,
            "songs": quest.songs,
            "co_op": quest.co_op,
            "new_game_plus": quest.new_game_plus,
            "variables": quest.variables,
            "metadata": quest.metadata,
        }

    def _step_to_dict(self, step: QuestStep) -> dict:
        return {
            "id": step.id,
            "name": step.name,
            "title": step.title,
            "hint": step.hint,
            "trigger": step.trigger,
            "pos": step.pos,
            "radius": step.radius,
            "count": step.count,
            "seconds": step.seconds,
            "item": step.item,
            "colour": step.colour,
            "reward": step.reward,
            "next": step.next,
            "marker": step.marker,
            "objective_type": step.objective_type,
            "requires": step.requires,
            "conditions": step.conditions,
            "hidden": step.hidden,
            "optional": step.optional,
            "timed": step.timed,
            "parallel_group": step.parallel_group,
            "on_complete": step.on_complete,
            "on_fail": step.on_fail,
            "metadata": step.metadata,
        }

    def _dict_to_quest(self, data: dict) -> QuestDefinition:
        steps = [QuestStep(**s) for s in data.get("steps", [])]
        return QuestDefinition(
            version=data.get("version", 1),
            id=data.get("id", ""),
            name=data.get("name", ""),
            map=data.get("map", ""),
            map_title=data.get("map_title", ""),
            frame=data.get("frame", {}),
            start_text=data.get("start_text", ""),
            end_text=data.get("end_text", ""),
            reward=data.get("reward", {"kind": "none", "value": ""}),
            steps=steps,
            boss=data.get("boss", {}),
            songs=data.get("songs", []),
            co_op=data.get("co_op", {}),
            new_game_plus=data.get("new_game_plus", {}),
            variables=data.get("variables", {}),
            metadata=data.get("metadata", {}),
        )

    def generate_gsc_tables(self, quest: QuestDefinition) -> str:
        """Generate GSC table rows for the quest runtime."""
        lines = []

        # Quest head row
        frame = quest.frame
        anchor = frame.get("anchor", [0, 0, 0])
        yaw = frame.get("yaw", 0)
        follow = frame.get("follow", "-")
        lines.append(f'{quest.version}|{quest.id}|{quest.name}|{quest.map}|'
                     f'{frame.get("mode", "anchor")}|'
                     f'{anchor[0]} {anchor[1]} {anchor[2]}|'
                     f'{yaw}|{follow}|{quest.start_text}|{quest.end_text}|'
                     f'{quest.reward.get("kind", "none")}|{quest.reward.get("value", "")}')

        # Step rows
        for step in quest.steps:
            pos_str = f"{step.pos[0]} {step.pos[1]} {step.pos[2]}"
            requires = ",".join(step.requires) if step.requires else ""
            lines.append(f'{step.id}|{step.name}|{step.hint}|{step.trigger}|'
                         f'{pos_str}|{step.radius}|{step.count}|{step.seconds}|'
                         f'{step.item}|{step.colour}|'
                         f'{step.reward.get("kind", "none")}|{step.reward.get("value", "")}|'
                         f'{step.next}|{1 if step.marker else 0}|'
                         f'{step.objective_type}|{step.parallel_group}|'
                         f'{1 if step.hidden else 0}|{1 if step.optional else 0}|'
                         f'{step.timed}|{",".join(step.conditions)}|'
                         f'{",".join(step.on_complete)}|{",".join(step.on_fail)}')

        # Boss row
        if quest.boss:
            bp = quest.boss.get("pos", [0, 0, 0])
            lines.append(f'{quest.boss.get("name", "")}|{quest.boss.get("ai_type", "")}|'
                         f'{",".join(quest.boss.get("fallbacks", []))}|'
                         f'{quest.boss.get("base_hp", 0)}|{quest.boss.get("hp_per_player", 0)}|'
                         f'{bp[0]} {bp[1]} {bp[2]}|{quest.boss.get("radius", 0)}|'
                         f'{1 if quest.boss.get("lock", False) else 0}|'
                         f'{quest.boss.get("reward", {}).get("kind", "none")}|'
                         f'{quest.boss.get("reward", {}).get("value", "")}|'
                         f'{quest.boss.get("start_text", "")}|{quest.boss.get("end_text", "")}|'
                         f'{quest.boss.get("scale", 1.0)}')

            for phase in quest.boss.get("phases", []):
                lines.append(f'{phase.get("pct", 0)}|{phase.get("name", "")}|'
                             f'{phase.get("ability", "none")}|{phase.get("value", 0)}|'
                             f'{phase.get("every_s", 0)}|{phase.get("adds_type", "")}|'
                             f'{phase.get("adds_count", 0)}|{phase.get("text", "")}')

        # Songs
        for i, song in enumerate(quest.songs):
            lines.append(f'g{i}={song.get("id", "")}|{song.get("name", "")}|'
                         f'{song.get("activate", "")}|{song.get("hold_s", 0)}|'
                         f'{song.get("radius", 0)}|{1 if song.get("ordered", False) else 0}|'
                         f'{song.get("reset", "")}|{song.get("repeat", 0)}|'
                         f'{song.get("cooldown_s", 0)}|{1 if song.get("hide_found", False) else 0}|'
                         f'{song.get("alias", "")}|{song.get("music", "")}|'
                         f'{song.get("feedback_alias", "")}|{song.get("done_alias", "")}|'
                         f'{song.get("reward", {}).get("kind", "none")}|'
                         f'{song.get("reward", {}).get("value", "")}|'
                         f'{song.get("found_text", "")}|{song.get("done_text", "")}|'
                         f'{song.get("credit", "")}|{song.get("items", "")}')

        # Co-op
        if quest.co_op:
            lines.append(f'co={quest.co_op.get("start", "now")}|'
                         f'{quest.co_op.get("start_round", 0)}|'
                         f'{quest.co_op.get("stock_flag", "")}|'
                         f'{quest.co_op.get("stock_ee", "")}')

        return "\n".join(lines)


def demo():
    """Create a demo quest showing all features."""
    engine = QuestEngine()

    # Main quest: The Forgotten Ritual
    quest = QuestDefinition(
        id="forgotten_ritual",
        name="THE FORGOTTEN RITUAL",
        map="zm_sat_firefly",
        map_title="Mustafar (Harvest layout)",
        frame={
            "mode": "anchor",
            "anchor": [0, 0, 0],
            "yaw": 0,
            "follow": "host",
        },
        start_text="Ancient symbols glow in the darkness. The ritual must be completed.",
        end_text="The seal is broken. The Forgotten One awakens.",
        reward={"kind": "wonder", "value": ""},
        variables={
            "ritual_progress": 0,
            "souls_collected": 0,
            "code_entered": False,
        },
        steps=[
            # Sequential chain: Power -> Find Codex -> Decode -> Ritual
            QuestStep(
                id="s01_power",
                name="RESTORE POWER",
                hint="Turn on the main power switch in the Generator Room",
                trigger="interact",
                pos=[100.0, 200.0, 50.0],
                radius=90,
                count=1,
                seconds=2,
                colour="yellow",
                reward={"kind": "points", "value": "500"},
                next="s02_codex",
                requires=["start"],
            ),
            QuestStep(
                id="s02_codex",
                name="FIND THE CODEX",
                hint="Follow the marker to the hidden library alcove",
                trigger="collect",
                pos=[-500.0, 800.0, 100.0],
                radius=60,
                count=1,
                item="Ancient Codex",
                colour="cyan",
                reward={"kind": "none", "value": ""},
                next="s03_decode",
                requires=["s01_power"],
            ),
            # Parallel objectives: collect 3 soul vessels in any order
            QuestStep(
                id="s03a_soul1",
                name="COLLECT SOUL VESSEL I",
                hint="Defeat the elite zombie near the altar to claim the vessel",
                trigger="kill",
                pos=[300.0, -400.0, 50.0],
                radius=200,
                count=1,
                colour="purple",
                reward={"kind": "points", "value": "1000"},
                next="s04_ritual",
                requires=["s02_codex"],
                objective_type="parallel",
                parallel_group="souls",
                on_complete=["quest_var_add:souls_collected:1"],
            ),
            QuestStep(
                id="s03b_soul2",
                name="COLLECT SOUL VESSEL II",
                hint="Shoot the glowing crystals in the correct sequence",
                trigger="shoot",
                pos=[-200.0, -600.0, 80.0],
                radius=100,
                count=3,
                seconds=30,
                colour="purple",
                reward={"kind": "points", "value": "1000"},
                next="s04_ritual",
                requires=["s02_codex"],
                objective_type="parallel",
                parallel_group="souls",
                on_complete=["quest_var_add:souls_collected:1"],
            ),
            QuestStep(
                id="s03c_soul3",
                name="COLLECT SOUL VESSEL III",
                hint="Survive the onslaught in the ritual chamber for 60 seconds",
                trigger="survive",
                pos=[0.0, 0.0, 50.0],
                radius=300,
                count=1,
                seconds=60,
                colour="purple",
                reward={"kind": "points", "value": "1500"},
                next="s04_ritual",
                requires=["s02_codex"],
                objective_type="parallel",
                parallel_group="souls",
                on_complete=["quest_var_add:souls_collected:1"],
            ),
            # Conditional: only unlocks after all 3 souls collected
            QuestStep(
                id="s04_ritual",
                name="PERFORM THE RITUAL",
                hint="Stand on the ritual markers in order: North, East, South, West",
                trigger="ritual",
                pos=[0.0, 0.0, 50.0],
                radius=150,
                count=4,
                seconds=10,
                colour="red",
                reward={"kind": "none", "value": ""},
                next="s05_boss",
                requires=["s03a_soul1", "s03b_soul2", "s03c_soul3"],
                conditions=["quest_var_eq:souls_collected:3"],
                objective_type="conditional",
                on_complete=["quest_var_set:ritual_progress:1"],
            ),
            # Boss fight
            QuestStep(
                id="s05_boss",
                name="DEFEAT THE FORGOTTEN ONE",
                hint="Kill the boss inside the arena. Avoid the shockwaves!",
                trigger="boss",
                pos=[0.0, 500.0, 50.0],
                radius=400,
                count=1,
                colour="red",
                reward={"kind": "wonder", "value": ""},
                next="",
                requires=["s04_ritual"],
                objective_type="sequential",
            ),
            # Optional hidden step: secret room
            QuestStep(
                id="s06_secret",
                name="THE HIDDEN VAULT",
                hint="Shoot the hidden switch behind the waterfall",
                trigger="find",
                pos=[1000.0, 1000.0, 200.0],
                radius=50,
                count=1,
                colour="orange",
                reward={"kind": "secret_room", "value": "vault_01"},
                next="",
                requires=["s05_boss"],
                hidden=True,
                optional=True,
                objective_type="optional",
            ),
            # Optional timed challenge
            QuestStep(
                id="s07_speedrun",
                name="SPEEDRUN: RITUAL IN 5 MINUTES",
                hint="Complete the ritual within 5 minutes of starting the quest",
                trigger="auto",
                pos=[0.0, 0.0, 50.0],
                radius=0,
                count=1,
                seconds=300,
                timed=300,
                colour="green",
                reward={"kind": "unlock", "value": "speedrun_title"},
                next="",
                requires=["s01_power"],
                optional=True,
                objective_type="timed",
                on_fail=["notify:speedrun_failed"],
            ),
        ],
        boss={
            "name": "THE FORGOTTEN ONE",
            "ai_type": "sat_spawner_zombie_abom_zm",
            "fallbacks": ["sat_spawner_zombie_mangler_zm", "sat_spawner_zombie_amalgam_zm"],
            "base_hp": 50000,
            "hp_per_player": 15000,
            "pos": [0.0, 500.0, 50.0],
            "radius": 400,
            "lock": True,
            "reward": {"kind": "wonder", "value": ""},
            "start_text": "The ground trembles. The Forgotten One rises.",
            "end_text": "The Forgotten One falls. The ritual is complete.",
            "scale": 1.2,
            "phases": [
                {"pct": 100, "name": "PHASE 1: AWAKENING", "ability": "none", "value": 0, "every_s": 0,
                 "adds_type": "sat_spawner_zombie_base_zm", "adds_count": 3, "text": "Minions spawn!"},
                {"pct": 66, "name": "PHASE 2: WRATH", "ability": "shockwave", "value": 100, "every_s": 15,
                 "adds_type": "sat_spawner_zombie_mangler_zm", "adds_count": 2, "text": "Shockwaves incoming!"},
                {"pct": 33, "name": "PHASE 3: DESPERATION", "ability": "teleport", "value": 0, "every_s": 10,
                 "adds_type": "sat_spawner_zombie_amalgam_zm", "adds_count": 1, "text": "The boss teleports!"},
                {"pct": 10, "name": "PHASE 4: FINAL STAND", "ability": "heal", "value": 25, "every_s": 0,
                 "adds_type": "", "adds_count": 0, "text": "The boss heals! Finish it!"},
            ],
        },
        co_op={
            "start": "now",
            "start_round": 0,
            "stock_flag": "",
            "stock_ee": "",
        },
    )

    # Validate
    issues = engine.validate(quest)
    if issues:
        print("VALIDATION ISSUES:")
        for issue in issues:
            print(f"  - {issue}")
    else:
        print("Quest validation: OK")

    # Topological order
    order = engine.topological_order(quest)
    print(f"Execution order: {order}")

    # Save
    path = engine.save(quest)
    print(f"Saved to: {path}")

    # Generate GSC tables
    gsc = engine.generate_gsc_tables(quest)
    print("\nGSC Tables:")
    print(gsc)

    # Convert to EE Maker format
    ee = engine.to_ee_maker(quest)
    print(f"\nEE Maker steps: {len(ee['steps'])}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["demo", "validate", "compile", "export-gsc", "load"])
    ap.add_argument("quest_id", nargs="?", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    engine = QuestEngine()

    if a.cmd == "demo":
        demo()
        return 0

    if a.cmd == "validate":
        if not a.quest_id:
            print("Usage: quest_engine.py validate <quest_id>")
            return 1
        quest = engine.load(a.quest_id)
        issues = engine.validate(quest)
        if issues:
            print("ISSUES:")
            for i in issues:
                print(f"  - {i}")
            return 1
        else:
            print("OK")
            return 0

    if a.cmd == "compile":
        if not a.quest_id:
            print("Usage: quest_engine.py compile <quest_id> [--out file.gsc]")
            return 1
        quest = engine.load(a.quest_id)
        issues = engine.validate(quest)
        if issues:
            print("VALIDATION FAILED:")
            for i in issues:
                print(f"  - {i}")
            return 1
        gsc = engine.generate_gsc_tables(quest)
        out = a.out or os.path.join(engine.runtime_dir, f"{quest.id}_tables.gsc")
        with open(out, "w", encoding="utf-8") as f:
            f.write(gsc)
            f.write("\n")
        print(f"Generated GSC tables: {out}")
        return 0

    if a.cmd == "export-gsc":
        if not a.quest_id:
            print("Usage: quest_engine.py export-gsc <quest_id> [--out file.gsc]")
            return 1
        quest = engine.load(a.quest_id)
        gsc = engine.generate_gsc_tables(quest)
        out = a.out or os.path.join(engine.runtime_dir, f"{quest.id}_tables.gsc")
        with open(out, "w", encoding="utf-8") as f:
            f.write(gsc)
            f.write("\n")
        print(f"Exported GSC tables: {out}")
        return 0

    if a.cmd == "load":
        if not a.quest_id:
            print("Usage: quest_engine.py load <quest_id>")
            return 1
        quest = engine.load(a.quest_id)
        print(json.dumps(engine._quest_to_dict(quest), indent=2))
        return 0


if __name__ == "__main__":
    sys.exit(main())