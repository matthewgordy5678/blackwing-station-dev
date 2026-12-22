"""
map_ee_maker.py (12-05): Easter Egg Maker - Visual EE Designer using Universal Script Library
Blocker 2 Integration - Creates custom EE scripts for own maps

Uses: bo3_universal_script.py catalog + translator
Integrates with: Map Maker (map_maker.pyw), Copy & Paste tools
"""

import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Any

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

try:
    import bo3_universal_script as BUS
    _BUS_AVAILABLE = True
except Exception:
    _BUS_AVAILABLE = False
    BUS = None


class EEMaker:
    """Visual EE Maker for designing custom Easter Eggs."""
    
    def __init__(self):
        if not _BUS_AVAILABLE:
            raise RuntimeError("Universal script library not available")
        self.integration = BUS.ScriptCompatIntegration()
        self.catalog = self.integration.catalog
    
    def create_ee_project(self, map_name: str, title: str = "") -> Dict:
        """Create a new EE project structure."""
        return {
            "format": "blackwing_ee_maker",
            "version": 1,
            "map": map_name,
            "title": title or f"{map_name} Custom EE",
            "steps": [],
            "wonder_weapon": None,
            "boss": None,
            "settings": {
                "ee_mode": "directed",
                "doors_needed": 3,
                "files": 3,
                "calm_kills": 25,
                "boss_base_hp": 40000,
                "arena_r": 700
            }
        }
    
    def add_step(self, ee_project: Dict, step_id: str, custom_params: Dict = None) -> bool:
        """Add a step to the EE project."""
        step_template = self.integration.get_step_template(step_id)
        if not step_template:
            return False
        
        step = {
            "id": step_template.id,
            "title": step_template.title,
            "words": step_template.words,
            "cap": step_template.cap,
            "kind": step_template.kind,
            "needs": step_template.needs,
            "custom_params": custom_params or step_template.custom_params
        }
        ee_project["steps"].append(step)
        return True
    
    def remove_step(self, ee_project: Dict, step_id: str) -> bool:
        """Remove a step from the EE project."""
        for i, step in enumerate(ee_project["steps"]):
            if step["id"] == step_id:
                ee_project["steps"].pop(i)
                return True
        return False
    
    def set_wonder_weapon(self, ee_project: Dict, map_name: str = None):
        """Set wonder weapon from catalog or custom."""
        map_name = map_name or ee_project["map"]
        ww = self.integration.get_wonder_weapon(map_name)
        if ww:
            ee_project["wonder_weapon"] = {
                "ww_name": ww.ww_name,
                "ww_bases": ww.ww_bases,
                "effect_type": ww.effect_type,
                "effect_params": ww.effect_params,
                "alt_name": ww.alt_name,
                "alt_params": ww.alt_params,
                "boss_mult": ww.boss_mult,
                "other_on_boss": ww.other_on_boss
            }
            return True
        return False
    
    def set_custom_wonder_weapon(self, ee_project: Dict, config: Dict):
        """Set a custom wonder weapon configuration."""
        ee_project["wonder_weapon"] = config
    
    def set_boss(self, ee_project: Dict, map_name: str = None):
        """Set boss from catalog or custom."""
        map_name = map_name or ee_project["map"]
        boss = self.integration.get_boss(map_name)
        if boss:
            ee_project["boss"] = {
                "boss_name": boss.boss_name,
                "base_hp": boss.base_hp,
                "minions": boss.minions,
                "minion_every_s": boss.minion_every_s,
                "shock_every_s": boss.shock_every_s,
                "shock_range": boss.shock_range,
                "shock_damage": boss.shock_damage,
                "reward": boss.reward,
                "arena_r": boss.arena_r,
                "arena_edge": boss.arena_edge,
                "arena_spread": boss.arena_spread
            }
            return True
        return False
    
    def set_custom_boss(self, ee_project: Dict, config: Dict):
        """Set a custom boss configuration."""
        ee_project["boss"] = config
    
    def generate_script(self, ee_project: Dict) -> str:
        """Generate the GSC script from the EE project."""
        map_name = ee_project["map"]
        steps_data = ee_project["steps"]
        
        # Convert to step objects
        steps = []
        for s in steps_data:
            steps.append(BUS.BO3StepType(
                id=s["id"],
                title=s["title"],
                words=s["words"],
                cap=s["cap"],
                kind=s["kind"],
                needs=s.get("needs"),
                custom_params=s.get("custom_params", {}),
                maps_used=[map_name]
            ))
        
        # Get wonder weapon and boss configs
        ww = None
        if ee_project.get("wonder_weapon"):
            ww = BUS.WonderWeaponConfig(
                map_name=map_name,
                ww_name=ee_project["wonder_weapon"]["ww_name"],
                ww_bases=ee_project["wonder_weapon"]["ww_bases"],
                effect_type=ee_project["wonder_weapon"]["effect_type"],
                effect_params=ee_project["wonder_weapon"]["effect_params"],
                alt_name=ee_project["wonder_weapon"]["alt_name"],
                alt_params=ee_project["wonder_weapon"]["alt_params"],
                boss_mult=ee_project["wonder_weapon"]["boss_mult"],
                other_on_boss=ee_project["wonder_weapon"]["other_on_boss"]
            )
        
        boss = None
        if ee_project.get("boss"):
            boss = BUS.BossConfig(
                map_name=map_name,
                boss_name=ee_project["boss"]["boss_name"],
                base_hp=ee_project["boss"]["base_hp"],
                minions=ee_project["boss"]["minions"],
                minion_every_s=ee_project["boss"]["minion_every_s"],
                shock_every_s=ee_project["boss"]["shock_every_s"],
                shock_range=ee_project["boss"]["shock_range"],
                shock_damage=ee_project["boss"]["shock_damage"],
                reward=ee_project["boss"]["reward"],
                arena_r=ee_project["boss"]["arena_r"],
                arena_edge=ee_project["boss"]["arena_edge"],
                arena_spread=ee_project["boss"]["arena_spread"]
            )
        
        translator = BUS.BO3ToBO7Translator(self.catalog)
        return translator.generate_ee_script(map_name, steps, ww, boss)
    
    def save_project(self, ee_project: Dict, filepath: str) -> bool:
        """Save EE project to JSON file."""
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(ee_project, f, indent=2)
            return True
        except Exception:
            return False
    
    def load_project(self, filepath: str) -> Optional[Dict]:
        """Load EE project from JSON file."""
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception:
            return None
    
    def get_available_steps(self, map_name: str = None) -> List[Dict]:
        """Get available step types, optionally filtered by map."""
        if map_name:
            steps = self.integration.get_map_step_types(map_name)
        else:
            steps = self.integration.get_all_step_types()
        return [{
            "id": st.id,
            "title": st.title,
            "words": st.words,
            "cap": st.cap,
            "kind": st.kind,
            "needs": st.needs,
            "maps_used": st.maps_used,
            "custom_params": st.custom_params
        } for st in steps]
    
    def get_step_categories(self) -> Dict[str, List[Dict]]:
        """Get steps organized by category."""
        all_steps = self.integration.get_all_step_types()
        categories = {
            "map_chain": [],      # Yellow chain (map's own steps)
            "custom_chain": [],   # Red chain (our added steps)
            "real_egg": [],       # Real egg steps (map chain, special)
            "extended": []        # Extended quest steps (proto/generic)
        }
        
        for st in all_steps:
            step_data = {
                "id": st.id,
                "title": st.title,
                "words": st.words,
                "cap": st.cap,
                "kind": st.kind,
                "needs": st.needs,
                "maps_used": st.maps_used
            }
            
            if st.kind == "map":
                if st.custom_params.get("real") or "r" in st.id:
                    categories["real_egg"].append(step_data)
                else:
                    categories["map_chain"].append(step_data)
            else:
                if st.id in ["sigils", "carry", "run", "hold", "wwkills", "knife", "survive", "brute", "trial", "sym"]:
                    categories["extended"].append(step_data)
                else:
                    categories["custom_chain"].append(step_data)
        
        return categories


def main():
    """Command-line interface for EE Maker."""
    import argparse
    
    ap = argparse.ArgumentParser(description="Blackwing EE Maker - Design custom Easter Eggs")
    sp = ap.add_subparsers(dest="cmd", required=True)
    
    # Create new EE project
    c = sp.add_parser("new", help="Create new EE project")
    c.add_argument("map", help="Map name (e.g., zm_prototype, zm_harvest_feast)")
    c.add_argument("--title", default="", help="EE title")
    c.add_argument("--out", default=None, help="Output file")
    
    # Add step
    a = sp.add_parser("add-step", help="Add step to EE project")
    a.add_argument("project", help="EE project file")
    a.add_argument("step_id", help="Step ID from catalog")
    a.add_argument("--out", default=None, help="Output file (default: overwrite)")
    
    # List steps
    l = sp.add_parser("list-steps", help="List available step types")
    l.add_argument("--map", default=None, help="Filter by map")
    l.add_argument("--category", default=None, choices=["map_chain", "custom_chain", "real_egg", "extended", "all"])
    
    # Set wonder weapon
    w = sp.add_parser("set-ww", help="Set wonder weapon from catalog")
    w.add_argument("project", help="EE project file")
    w.add_argument("--map", default=None, help="Map to use (default: project map)")
    w.add_argument("--out", default=None, help="Output file")
    
    # Set boss
    b = sp.add_parser("set-boss", help="Set boss from catalog")
    b.add_argument("project", help="EE project file")
    b.add_argument("--map", default=None, help="Map to use (default: project map)")
    b.add_argument("--out", default=None, help="Output file")
    
    # Generate script
    g = sp.add_parser("generate", help="Generate GSC script from EE project")
    g.add_argument("project", help="EE project file")
    g.add_argument("--out", default=None, help="Output GSC file")
    
    # Show catalog
    cat = sp.add_parser("catalog", help="Show full catalog")
    cat.add_argument("--out", default=None, help="Save catalog to JSON")
    
    args = ap.parse_args()
    
    if not _BUS_AVAILABLE:
        print("ERROR: Universal script library (bo3_universal_script.py) not available")
        return 1
    
    maker = EEMaker()
    
    if args.cmd == "new":
        proj = maker.create_ee_project(args.map, args.title)
        out = args.out or f"{args.map}_ee.json"
        maker.save_project(proj, out)
        print(f"Created EE project: {out}")
        return 0
    
    elif args.cmd == "add-step":
        proj = maker.load_project(args.project)
        if not proj:
            print(f"ERROR: Could not load {args.project}")
            return 1
        if maker.add_step(proj, args.step_id):
            out = args.out or args.project
            maker.save_project(proj, out)
            print(f"Added step {args.step_id} to {out}")
        else:
            print(f"ERROR: Unknown step {args.step_id}")
            return 1
        return 0
    
    elif args.cmd == "list-steps":
        if args.category and args.category != "all":
            cats = maker.get_step_categories()
            steps = cats.get(args.category, [])
        else:
            steps = maker.get_available_steps(args.map)
        
        for st in steps:
            kind_mark = "🟡" if st["kind"] == "map" else "🔴"
            print(f"{kind_mark} {st['id']:20s} [{st['kind']:4s}] cap={st['cap']:2d}  {st['title']}")
            if st.get("needs"):
                print(f"    needs: {st['needs']}")
        return 0
    
    elif args.cmd == "set-ww":
        proj = maker.load_project(args.project)
        if not proj:
            print(f"ERROR: Could not load {args.project}")
            return 1
        if maker.set_wonder_weapon(proj, args.map):
            out = args.out or args.project
            maker.save_project(proj, out)
            print(f"Set wonder weapon for {args.map or proj['map']}")
        else:
            print(f"No wonder weapon config for {args.map or proj['map']}")
            return 1
        return 0
    
    elif args.cmd == "set-boss":
        proj = maker.load_project(args.project)
        if not proj:
            print(f"ERROR: Could not load {args.project}")
            return 1
        if maker.set_boss(proj, args.map):
            out = args.out or args.project
            maker.save_project(proj, out)
            print(f"Set boss for {args.map or proj['map']}")
        else:
            print(f"No boss config for {args.map or proj['map']}")
            return 1
        return 0
    
    elif args.cmd == "generate":
        proj = maker.load_project(args.project)
        if not proj:
            print(f"ERROR: Could not load {args.project}")
            return 1
        script = maker.generate_script(proj)
        if args.out:
            with open(args.out, 'w', encoding='utf-8') as f:
                f.write(script)
            print(f"Generated EE script: {args.out}")
        else:
            print(script)
        return 0
    
    elif args.cmd == "catalog":
        cat = maker.integration.export_catalog_json(args.out or "bo3_script_catalog.json")
        print(f"Catalog exported")
        return 0
    
    return 1


if __name__ == "__main__":
    sys.exit(main())