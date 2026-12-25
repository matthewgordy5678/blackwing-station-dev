"""Runs in a Python that has Panda3D (bw_port/ttcc.py starts it); needs nothing else of Blackwing.

  extract <resources> <out>                   phase_*.mf -> <out>/phase_*/... , only pictures, models, fonts and layouts. The game's own files are only read
  build <out> <map.gltf> <layout.json>        the layouts (.dna) put together as the game does it -> one glTF (Y up, Panda units) + <map>.report.json

Files with a password are refused, never opened another way.
layout.json = {"areas": [{"name", "layout": "phase_4/dna/x.dna", "storages": [...], "matrix": 16 numbers or null}],
               "only_places": true = no map, only <map>.places.json: where things and floors are, so that ttcc.py can plan,
               "tubes": ways to dig between two tunnel mouths, "cover": {area: squares of its floor}, what of other areas stands on them goes}"""
import collections
import json
import math
import os
import re
import sys

import numpy as xp                                               # np is a NodePath here, as everywhere in Panda3D programs

KEEP = re.compile(r"(?i)\.(bam|egg|egg\.pz|dna|png|jpg|jpeg|rgb|rgba|tif|tiff|bmp|dds|txo|ttf|otf)$")
DROP = re.compile(r"(?i)shadow|(^|_)winter(_|$)|^collision|(^|_)(camera_?barrier|camera_?collide)(_|$)|hole_(left|right)")      # drawn by the game as something else, or only at Christmas: the snow lies on the grass in the same file
NPC = re.compile(r"(?i)npc|fisherman|suit_building_origin|battle_cell")
GRASS, GREEN = "phase_6/maps/rural_grassB.png", (.45, .78, .36)     # in December the game's files hold snow instead of grass: every grass picture is the same white one, and the big grounds are
SNOWED = re.compile(r"(?i)^(ttcc_(ttc|aa|yott)_ground|golf_hub_grass)$")      # grey where grass was. So they get the green of the game's one grass picture that stayed green. The Brrrgh keeps its snow (cc_t_ara_tb_floor_snow)
SNOWY_PART = {"daisys_garden_safezone_palette_3cmla_1": (0, 0, .5, .905)}      # joined pictures: only this part of them is the ground (shares of the width and height)
SMALL = 400                                                      # square units: the paint on smaller things becomes one colour, unless it is strong
CLIP = "bw_clip_player"                                            # solid but never drawn: the name the whole tool uses for it
CELL = 10                                                           # feet
TUBE = 19.0, 10.4                                                   # width and height of the way through a tunnel: the narrowest of the game's
TUNNEL_PICTURES = {"floor": "phase_3.5/maps/cobblestone_brown.png", "ceiling": "phase_5/maps/tunnel_n_ceiling.png", "wall": "phase_3.5/maps/tunnel_interior.png"}      # the game's own
WATER, RIM = re.compile(r"(?i)water(?!fall|_?tower|melon|ing)"), 3         # feet
LONG, RAISE = 100, 8                                                # feet: a hedge or railing longer than this divides the map. Its unseen wall gets this much higher, or players and zombies hop over it and past a closed door
OPEN = re.compile(r"(?i)trigger")                                  # solids that only start something
OUT = .05                                                        # a picture laid on a wall stands this far in front of it (panda units), so the two do not flicker


# ------------------------------------------------------------------------------------------------ the archives
def extract(res, out):
    from panda3d.core import Filename, Multifile
    n = size = 0
    for d, _s, fs in sorted(os.walk(res)):
        for p in sorted(fs):
            if not re.match(r"(?i)phase_[\w.]+\.mf$", p):
                continue
            m = Multifile()
            if not m.openRead(Filename.fromOsSpecific(os.path.join(d, p))):
                sys.exit("STOPPED: %s can not be read as a Panda3D archive (still downloading?)" % p)
            for i in range(m.getNumSubfiles()):
                f = m.getSubfileName(i)
                if not KEEP.search(f):
                    continue
                if m.isSubfileEncrypted(i):
                    sys.exit("STOPPED: %s in %s has a password. Protected files are not opened" % (f, p))
                q = os.path.realpath(os.path.join(out, f))
                if os.path.commonpath([q, os.path.realpath(out)]) != os.path.realpath(out):
                    sys.exit("STOPPED: %s in %s leads out of the folder" % (f, p))
                if os.path.isfile(q) and os.path.getsize(q) == m.getSubfileLength(i):
                    continue
                os.makedirs(os.path.dirname(q), exist_ok=True)
                with open(q, "wb") as h:
                    h.write(bytes(m.readSubfile(i)))
                n, size = n + 1, size + m.getSubfileLength(i)
    print("extracted %d files, %.0f MB" % (n, size / 1e6))


# ------------------------------------------------------------------------------------------------ the layout language
def parse(text):
    """word ["name" ...] [ ... ] -> (word, names, [values and blocks])"""
    text = re.sub(r"(?m)//.*$", "", text)
    tok = re.findall(r'"[^"]*"|\[|\]|[^\s\[\]",]+', text)
    at = 0

    def block():
        nonlocal at
        rows, head = [], []
        while at < len(tok) and tok[at] != "]":
            t = tok[at]
            at += 1
            if t != "[":
                head.append(t)
                continue
            k = max((i for i, h in enumerate(head) if h[0] != '"' and re.match(r"[A-Za-z_]", h)), default=None)
            inner = block()
            at += 1
            if k is None:
                raise ValueError("a block without a word near %r" % tok[max(0, at - 8):at])
            rows += head[:k]
            rows.append((head[k], [h.strip('"') for h in head[k + 1:]], inner))
            head = []
        return rows + head
    return block()


kids = lambda b, *w: [r for r in b if isinstance(r, tuple) and (not w or r[0] in w)]
values = lambda b: [r.strip('"') for r in b if isinstance(r, str)]


def one(b, word, default=None):
    r = kids(b, word)
    return values(r[0][2]) if r else default


def nums(b, word, default):
    r = one(b, word)
    return [float(x) for x in r] if r else list(default)


# ------------------------------------------------------------------------------------------------ the game's scene
class World:
    def __init__(self, root):
        from panda3d.core import Filename, Loader, NodePath, getModelPath, loadPrcFileData
        loadPrcFileData("", "window-type none\naudio-library-name null\nnotify-level-pnmimage error\nnotify-level-gobj error\ntextures-power-2 none\nmodel-cache-dir\n")
        getModelPath().clear()
        getModelPath().prependDirectory(Filename.fromOsSpecific(root))
        self.root, self.loader, self.top = root, Loader.getGlobalPtr(), NodePath("top")
        self.files, self.code, self.tex, self.fonts, self.missing, self.warn, self.places = {}, {}, {}, {}, collections.Counter(), collections.Counter(), []

    def load(self, name):
        from panda3d.core import Filename, LoaderOptions, NodePath
        if name not in self.files:
            f = next((f for f in ([name] if name.endswith((".bam", ".egg")) else [name + ".bam", name + ".egg"]) if os.path.isfile(os.path.join(self.root, f))), None)
            n = self.loader.loadSync(Filename.fromOsSpecific(os.path.join(self.root, f)), LoaderOptions(LoaderOptions.LF_no_cache)) if f else None
            if n is None:
                self.missing["model file " + name] += 1
            self.files[name] = NodePath(n) if n else None
        return self.files[name]

    def storage(self, path):
        p = os.path.join(self.root, path)
        if not os.path.isfile(p):
            self.missing["storage " + path] += 1
            return
        with open(p, encoding="utf-8", errors="replace") as f:
            rows = parse(f.read())
        for w, name, b in kids(rows):
            if w == "store_texture":
                v = values(b)
                self.tex[v[1]] = v[2]
            elif w == "store_font":
                v = values(b)
                self.fonts[v[1]] = v[2]
            elif w in ("model", "place_model", "hood_model"):
                for _w, _n, s in kids(b, "store_node"):
                    v = values(s)
                    self.code[v[1]] = (name[0], v[2] if len(v) > 2 else v[1])

    def find(self, code, count=True):
        """the model part a code of the layout means, or None"""
        if code not in self.code:
            if count:
                self.missing["code " + code] += 1
            return None
        f, node = self.code[code]
        m = self.load(f)
        if m is None or not node:
            return m
        q = m.find("**/" + node)
        if q.isEmpty():
            if count:
                self.missing["part %s of %s" % (node, f)] += 1
            return None
        return q

    def picture(self, code):
        from panda3d.core import Filename, TexturePool
        f = self.tex.get(code)
        t = f and TexturePool.loadTexture(Filename(f))
        if not t:
            self.missing["picture " + code] += 1
        return t

    # -- one word of the layout after the other
    def place(self, np, b):
        np.setPosHprScale(*nums(b, "pos", (0, 0, 0)), *nums(b, "nhpr" if one(b, "nhpr") else "hpr", (0, 0, 0)), *nums(b, "scale", (1, 1, 1)))
        c = one(b, "color")
        if c:
            np.setColor(*map(float, c))

    def copy(self, code, parent, b, name=None):
        src = self.find(code)
        if src is None:
            return None
        np = src.copyTo(parent)
        np.setName(name or code)
        self.place(np, b)
        return np

    def walk(self, rows, parent, area):
        for w, name, b in kids(rows):
            name = name[0] if name else ""
            code = (one(b, "code") or [""])[0]
            if w in ("group", "visgroup"):
                self.walk(b, parent.attachNewNode(name.split(":")[0] or w), area)
            elif w == "node":
                np = parent.attachNewNode(name)
                self.place(np, b)
                self.walk(b, np, area)
            elif w in ("prop", "anim_prop", "interactive_prop", "landmark_building", "anim_building", "street"):
                here = parent.attachNewNode(name)
                self.place(here, [r for r in b if not (isinstance(r, tuple) and r[0] in ("scale", "color"))])
                self.spot(w, name, code, here, area)
                if code in ("DCS", "") or NPC.search(name):      # places for people of the game, nothing drawn
                    here.removeNode()
                    continue
                here.removeNode()
                np = self.copy(code, parent, b, name)
                if np is None:
                    continue
                self.front(np, self.places[-1])
                if w == "street":
                    for part, t in zip(("street", "sidewalk", "curb"), kids(b, "texture")):
                        q, pic = np.find("**/*_" + part), self.picture(values(t[2])[0])
                        if not q.isEmpty() and pic:
                            q.setTexture(pic, 1)
                self.parts(b, np, area)
            elif w == "flat_building":
                self.flat(name, b, parent, area)
            elif w == "sign":
                self.sign(b, parent)
            elif w in ("battle_cell", "vis", "pos", "nhpr", "hpr", "scale", "color", "code", "title", "article", "building_type", "anim", "cell_id", "texture", "width", "height", "count", "flags", "suit_edge"):
                pass
            elif w == "store_suit_point":                        # where the robots of the game walk: a floor for certain
                v = values(b)
                here = parent.attachNewNode("suit")
                here.setPos(*map(float, v[2:5]))
                self.spot(w, v[1], "", here, area)
                here.removeNode()
            else:
                self.warn["word %s" % w] += 1

    def spot(self, w, name, code, np, area):
        m = np.getMat(self.top)
        t = m.getRow3(3)
        self.places.append({"area": area, "kind": w, "name": name, "code": code, "at": [t[0], t[1], t[2]], "heading": math.degrees(math.atan2(-m[1][0], m[1][1]))})

    def front(self, np, row):
        """the mouth of a tunnel and the door of a house: a point of the model, and the way out of it"""
        for q in [q for q in (np.find("**/tunnel_origin"), np.find("**/*door_origin")) if not q.isEmpty()][:1]:
            lo, hi = np.getTightBounds(self.top) or (None, None)
            if lo is None:
                return
            p = q.getPos(self.top)
            x, y = p[0] - (lo[0] + hi[0]) / 2, p[1] - (lo[1] + hi[1]) / 2
            n = math.hypot(x, y) or 1
            row.update(front=[p[0], p[1], p[2]], out=[x / n, y / n])

    def parts(self, b, np, area):
        """what hangs on a building or a prop"""
        for w, name, c in kids(b, "door", "sign", "prop", "anim_prop", "interactive_prop", "node", "group"):
            if w == "door":
                self.door(c, np)
            elif w == "sign":
                self.sign(c, np)
            else:
                self.walk([(w, name, c)], np, area)

    def door(self, b, np):
        code = (one(b, "code") or [""])[0]
        src, at = self.find(code), np.find("**/*door_origin")
        if src is None or at.isEmpty():
            self.warn["door without a place"] += at.isEmpty()
            return
        d = src.copyTo(at)
        d.setPosHprScale(0, 0, 0, 0, 0, 0, 1, 1, 1)
        c = one(b, "color")
        if c:
            d.setColor(*map(float, c))
        d.setPythonTag("laid", 1)

    def flat(self, name, b, parent, area):
        width, np, z = nums(b, "width", (10,))[0], parent.attachNewNode(name), 0.0
        self.place(np, b)
        for w, _n, c in kids(b):
            if w == "wall":
                h, code = nums(c, "height", (10,))[0], (one(c, "code") or [""])[0]
                src = self.find(code)
                if src is not None:
                    wall = src.copyTo(np)
                    wall.setPosHprScale(0, 0, z, 0, 0, 0, width, 1, h)
                    col = one(c, "color")
                    if col:
                        wall.setColor(*map(float, col))
                    for k, _m, q in kids(c, "windows", "cornice", "flat_door", "door"):
                        self.on_wall(k, q, wall, width, h)
                z += h
            elif w in ("prop", "sign", "anim_prop", "interactive_prop", "node", "group"):
                self.parts([(w, _n, c)], np, area)
        if not z:
            np.removeNode()

    def on_wall(self, k, b, wall, width, height):
        """windows, cornice and door count from 0 to 1 over the wall, and keep their own size"""
        code, col = (one(b, "code") or [""])[0], one(b, "color")
        src = self.find(code)
        if src is None:
            return

        def put(x, z, s, q=src):
            n = q.copyTo(wall)
            n.setPosHprScale(x, 0, z, 0, 0, 0, s / width, s, s / height)
            if col:
                n.setColor(*map(float, col))
            n.setPythonTag("laid", 1)
        if k == "windows":
            s = 1.0 if width <= 5 else 1.15 if width <= 10 else 1.3
            n = int(nums(b, "count", (0,))[0])
            for x, z in {0: (), 1: ((.5, .5),), 2: ((.33, .5), (.66, .5)), 3: ((.33, .66), (.66, .66), (.5, .33))}.get(n, ((.33, .25), (.66, .25), (.33, .66), (.66, .66))):
                put(x, z, s)
        elif k == "cornice":
            for q in (src.find("**/*_d"), src.find("**/*_nd")):
                for q in [q] if not q.isEmpty() else []:
                    n = q.copyTo(wall)
                    n.setPosHprScale(0, 0, 1, 0, 0, 0, 1, 1, width / height)
                    if col:
                        n.setColor(*map(float, col))
                    n.setPythonTag("laid", 1)
        else:
            put(.5, 0, 1.0)

    def sign(self, b, np):
        from panda3d.core import TextNode, TransformState
        at = np.find("**/*sign_origin")
        at = np if at.isEmpty() else at
        code = one(b, "code")
        here = at.attachNewNode("sign")
        self.place(here, [r for r in b if not (isinstance(r, tuple) and r[0] == "color")])
        here.setPythonTag("laid", 1)
        if code:
            src = self.find(code[0])
            if src is not None:
                s = src.copyTo(here)
                s.setTransform(TransformState.makeIdentity())
                c = one(b, "color")
                if c:
                    s.setColor(*map(float, c))
        for _w, _n, q in kids(b, "baseline"):
            line = here.attachNewNode("baseline")
            self.place(line, q)
            line.setY(line.getY() - .1)
            line.setPythonTag("laid", 1)
            for _x, _y, g in kids(q, "graphic"):
                src = self.find((one(g, "code") or [""])[0])
                if src is not None:
                    self.place(src.copyTo(line), g)
            text = "".join((one(t[2], "letters") or [" "])[0] or " " for t in kids(q, "text"))
            font = self.font((one(q, "code") or [""])[0])
            if text.strip() and font:
                t = TextNode("text")
                t.setFont(font)
                t.setAlign(TextNode.ACenter)
                if "c" in (one(q, "flags") or [""])[0]:
                    text = text.upper()
                t.setText(text)
                c = one(q, "color")
                if c:
                    t.setTextColor(*map(float, c))
                line.attachNewNode(t.generate())

    def font(self, code):
        from panda3d.core import DynamicTextFont, Filename, StaticTextFont
        if code not in self.fonts:
            self.missing["font " + code] += 1
            self.fonts[code] = None
        f = self.fonts[code]
        if isinstance(f, str):
            if f.lower().endswith((".ttf", ".otf")):
                g = DynamicTextFont(Filename.fromOsSpecific(os.path.join(self.root, f))) if os.path.isfile(os.path.join(self.root, f)) else None
                if g:
                    g.setPixelsPerUnit(64)
                    g.setPageSize(512, 512)
            else:
                m = self.load(f)
                g = StaticTextFont(m.node()) if m else None
            if not g or not g.isValid():
                self.missing["font " + code] += 1
                g = None
            self.fonts[code] = f = g
        return f

    def area(self, a):
        for s in a["storages"]:
            self.storage(s)
        with open(os.path.join(self.root, a["layout"]), encoding="utf-8", errors="replace") as f:
            rows = parse(f.read())
        np = self.top.attachNewNode(a["name"])
        if a.get("matrix"):
            from panda3d.core import LMatrix4f
            np.setMat(LMatrix4f(*a["matrix"]))
        self.walk(rows, np, a["name"])
        return np


# ------------------------------------------------------------------------------------------------ the scene as numbers
class Bake:
    def __init__(self, world, folder, name="map"):
        self.new = "made/" + name                                # pictures of its own for every file, or two maps would overwrite each other's
        self.w, self.folder, self.rows, self.mats, self.alpha, self.made = world, folder, collections.OrderedDict(), {}, {}, {}
        self.count, self.clip = collections.Counter(), []

    def run(self, np, area, laid=0):
        from panda3d.core import CollisionNode, DecalEffect, LODNode, SequenceNode, SwitchNode
        n = np.node()
        if isinstance(n, CollisionNode):                         # see walls()
            return
        if n.isOverallHidden() or DROP.search(np.getName()):
            self.count["hidden or helper parts left out"] += 1
            return
        if np.hasPythonTag("laid"):
            laid += 1
        if n.isGeomNode():
            self.geoms(np, area, laid)
        if n.hasEffect(DecalEffect.getClassType()):
            laid += 1
        ch = list(np.getChildren())
        if isinstance(n, LODNode) and ch:                        # the nearest, best one
            near = min(range(min(len(ch), n.getNumSwitches())), key=n.getOut, default=0)
            self.count["simpler copies left out"] += len(ch) - 1
            ch = [ch[near]]
        elif isinstance(n, (SwitchNode, SequenceNode)) and ch:   # one picture of an animated part
            ch = [ch[min(max(n.getVisibleChild() if hasattr(n, "getVisibleChild") else 0, 0), len(ch) - 1)]]
        for c in ch:
            self.run(c, area, laid)

    def walls(self, top):
        """the walls the game's own players run into. Many are not to be seen (a fence is a flat picture, the meadow behind it goes on), so
        without them the map has no end. Only what stops a player: no floors, no camera walls, nothing that starts something"""
        from panda3d.core import CollisionBox, CollisionCapsule, CollisionPolygon, CollisionSphere
        for np in top.findAllMatches("**/+CollisionNode"):
            n = np.node()
            if not n.getIntoCollideMask().getWord() & 1 or OPEN.search(np.getName()):
                continue
            M = mat(np.getMat(self.w.top))
            lo, hi = xp.full(3, 1e9), xp.full(3, -1e9)
            for s in n.getSolids():
                if isinstance(s, CollisionPolygon):
                    p = xp.array([list(s.getPoint(i)) for i in range(s.getNumPoints())], float)
                    lo, hi = xp.minimum(lo, p.min(0)), xp.maximum(hi, p.max(0))
            divides = max((hi - lo)[:2]) >= LONG
            for s in n.getSolids():
                if not s.isTangible():
                    continue
                if isinstance(s, CollisionPolygon):
                    p = xp.array([list(s.getPoint(i)) for i in range(s.getNumPoints())], float)
                    f = [(0, i, i + 1) for i in range(1, len(p) - 1)]
                    a, b = p[:, 2].min(), p[:, 2].max()
                    if divides and 3 < b - a < 12 and abs(s.getNormal()[2]) < .1:
                        p[p[:, 2] > (a + b) / 2, 2] += RAISE
                        self.count["long low walls made higher, unseen"] += 1
                elif isinstance(s, CollisionBox):
                    p = xp.array([list(s.getPoint(i)) for i in range(8)], float)
                    p = xp.array([[(p[:, 0].min(), p[:, 0].max())[i & 1], (p[:, 1].min(), p[:, 1].max())[i >> 1 & 1], (p[:, 2].min(), p[:, 2].max())[i >> 2]] for i in range(8)]) 
                    f = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4), (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
                elif isinstance(s, (CollisionCapsule, CollisionSphere)):      # a post with eight sides
                    r = s.getRadius()
                    a, b = (s.getPointA(), s.getPointB()) if isinstance(s, CollisionCapsule) else (s.getCenter(), s.getCenter())
                    a, b = xp.array(list(a), float), xp.array(list(b), float)
                    lo, hi = min(a[2], b[2]) - (0 if isinstance(s, CollisionCapsule) else r), max(a[2], b[2]) + r
                    w, at = xp.arange(8) * math.pi / 4, (a + b)[:2] / 2
                    ring = at + r * xp.stack([xp.cos(w), xp.sin(w)], 1)
                    p = xp.concatenate([xp.c_[ring, xp.full(8, lo)], xp.c_[ring, xp.full(8, hi)]])
                    f = [t for i in range(8) for k in [(i + 1) % 8] for t in ((i, k, i + 8), (k, k + 8, i + 8))] + [(8, i + 8, i + 9) for i in range(1, 7)]
                else:
                    self.count["walls of another shape left out: " + type(s).__name__] += 1
                    continue
                self.clip.append((p @ M[:3, :3] + M[3, :3])[xp.array(f)].reshape(-1, 3))

    def floors(self, top):
        """the squares (CELL feet) where the game's players can stand: what an area really covers, without the scenery behind its fences"""
        out = set()
        for np in top.findAllMatches("**/+CollisionNode"):
            if np.node().getIntoCollideMask().getWord() & 2:
                M = mat(np.getMat(self.w.top))
                for s in np.node().getSolids():
                    if hasattr(s, "getPoints") or type(s).__name__ == "CollisionPolygon":
                        p = xp.array([list(s.getPoint(i)) for i in range(s.getNumPoints())], float) @ M[:3, :3] + M[3, :3]
                        for i in range(1, len(p) - 1):
                            a, b, c = p[0], p[i] - p[0], p[i + 1] - p[0]
                            k = max(1, int(max(xp.abs(b).max(), xp.abs(c).max()) / CELL * 2))
                            u, v = (q.ravel() / k for q in xp.meshgrid(xp.arange(k + 1), xp.arange(k + 1)))
                            q = (a + b * u[:, None] + c * v[:, None])[u + v <= 1 + 1e-9]
                            out.update(map(tuple, xp.floor(q[:, :2] / CELL).astype(int).tolist()))
        return sorted(out)

    def shores(self):
        """the game's people swim, zombies do not: the surface of the water is a floor. Along its edge it gets an unseen rim under the shore,
        so that nobody falls beside it to the bottom, where no way leads up again. Below it unseen floors a foot apart, or a slope that goes
        down under the surface would count as a way (the walker steps over anything lower than 40 inches)"""
        for (_area, m), parts in self.rows.items():
            if not WATER.search(m):
                continue
            for pos, nn, _uv in parts:
                t = pos.reshape(-1, 3, 3)[xp.abs(nn.reshape(-1, 3, 3)[:, 0, 2]) > .95]
                down = xp.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])[:, 2] < 0
                self.clip += [(xp.where(down[:, None, None], t, t[:, ::-1]) - (0, 0, k)).reshape(-1, 3) for k in range(1, 6)]      # they look down: nobody stands on them
                edges = {}
                for a, b, c in xp.rint(t * 100).astype(int).tolist():
                    for p, q, r in ((a, b, c), (b, c, a), (c, a, b)):
                        edges.setdefault(tuple(sorted((tuple(p), tuple(q)))), []).append(r)
                for (p, q), third in edges.items():
                    if len(third) != 1:
                        continue
                    p, q, r = xp.array(p) / 100, xp.array(q) / 100, xp.array(third[0]) / 100
                    d = (q - p)[:2]
                    n = xp.array([d[1], -d[0], 0]) / max(1e-6, math.hypot(*d))
                    n = -n if (r - p) @ n > 0 else n
                    along = xp.array([*d, 0]) / max(1e-6, math.hypot(*d))
                    low = xp.array([0, 0, .05])
                    s = [p - along * RIM - low, q + along * RIM - low, q + along * RIM + n * RIM - low, p - along * RIM + n * RIM - low]
                    if xp.cross(s[1] - s[0], s[2] - s[0])[2] < 0:
                        s = s[::-1]
                    self.clip.append(xp.array([s[k] for k in (0, 1, 2, 0, 2, 3)]))
                    self.count["edges of water closed, unseen"] += 1

    def tidy(self, tubes, cover):
        """after the areas were put together: the way through each tunnel is cut free and gets one straight tube, and what is only scenery of
        one area goes where another area stands"""
        def every(f):
            for (area, m), parts in self.rows.items():
                a = xp.concatenate([xp.c_[p[0], p[1], p[2]] for p in parts])
                a = f(a.reshape(-1, 3, 8), area)
                self.rows[area, m] = [(a[..., :3].reshape(-1, 3), a[..., 3:6].reshape(-1, 3), a[..., 6:].reshape(-1, 2))]
            if self.clip:
                self.clip = [f(xp.concatenate(self.clip).reshape(-1, 3, 3), None).reshape(-1, 3)]
        if cover:
            who = {}
            for i, (name, cells) in enumerate(cover.items()):
                for c in cells:
                    who.setdefault(tuple(c), set()).add(name)

            def foreign(t, area):
                c = xp.floor(t[..., :2].mean(1) / CELL).astype(int).tolist()
                return xp.array([bool(w) and area not in w for q in c for w in [who.get(tuple(q))]], bool) if len(t) else xp.zeros(0, bool)

            def scenery(t, area):
                if area is None or area not in cover:
                    return t
                for _ in range(7):                               # a big piece of meadow is cut into small ones first, where another area is near
                    big = xp.abs(t[:, [1, 2, 0], :2] - t[:, :, :2]).max((1, 2)) > 2 * CELL
                    near = xp.zeros(len(t), bool)
                    for i in xp.flatnonzero(big):
                        lo, hi = xp.floor(t[i, :, :2].min(0) / CELL).astype(int), xp.floor(t[i, :, :2].max(0) / CELL).astype(int)
                        near[i] = any(w and area not in w for x in range(lo[0], hi[0] + 1) for y in range(lo[1], hi[1] + 1) for w in [who.get((x, y))])
                    if not near.any():
                        break
                    a, b, c = t[near][:, 0], t[near][:, 1], t[near][:, 2]
                    d, e, f = (a + b) / 2, (b + c) / 2, (c + a) / 2
                    t = xp.concatenate([t[~near]] + [xp.stack(q, 1) for q in ((a, d, f), (d, b, e), (f, e, c), (d, e, f))])
                gone = foreign(t, area)
                self.count["pieces of scenery that stood in another area, left out"] += int(gone.sum())
                return t[~gone]
            every(scenery)
        for t in tubes:
            a, b = xp.array(t["a"], float), xp.array(t["b"], float)
            x = xp.array([b[0] - a[0], b[1] - a[1], 0])
            long = float(xp.linalg.norm(x))
            x /= long
            y, rise = xp.array([-x[1], x[0], 0]), (b[2] - a[2]) / long
            W, H = TUBE[0] / 2, TUBE[1]

            def frame(p):
                q = p - a
                along = q @ x
                return xp.stack([along, q @ y, q[..., 2] - along * rise], -1)

            planes = [(0, -1, -.05), (0, 1, long - .05), (1, -1, W), (1, 1, W), (2, -1, .7), (2, 1, H)]      # axis, side, how far: inside is side * value < far

            def cut(t, area):
                f = frame(t[..., :3])
                hit = xp.ones(len(t), bool)
                for ax, side, far in planes:
                    hit &= (side * f[..., ax] < far - 1e-6).any(1)
                if not hit.any():
                    return t
                out = [t[~hit]]
                for tri in t[hit]:
                    left = [tri]
                    for ax, side, far in planes:                 # what lies outside of one plane stays, the rest goes on to the next
                        new = []
                        for q in left:
                            d = side * frame(q[:, :3])[:, ax] - far
                            for keep, sign in ((True, 1), (False, -1)):
                                poly = []
                                for i in range(len(q)):
                                    k = (i + 1) % len(q)
                                    if d[i] * sign >= 0:
                                        poly.append(q[i])
                                    if d[i] * d[k] < 0:
                                        poly.append(q[i] + (q[k] - q[i]) * d[i] / (d[i] - d[k]))
                                if len(poly) > 2:
                                    if keep:
                                        out += [xp.stack([poly[0], poly[i], poly[i + 1]])[None] for i in range(1, len(poly) - 1)]
                                    else:
                                        new.append(xp.stack(poly))
                        left = new
                return xp.concatenate(out)
            every(cut)
            n = max(1, round(long / 20))
            for (m, p, q, up) in (("floor", (-W, 0), (W, 0), (0, 0, 1)), ("ceiling", (W, H), (-W, H), (0, 0, -1)), ("wall", (-W, H), (-W, 0), y), ("wall", (W, 0), (W, H), -y)):
                name = self.material(*self.tube_picture(m), [1, 1, 1, 1], False, True)
                for i in range(n):
                    c = [a + x * (long * s / n) + y * w + xp.array([0, 0, h + rise * long * s / n]) for s, (w, h) in ((i, p), (i, q), (i + 1, q), (i + 1, p))]
                    u = [(s * long / n / 20, h / H) if m == "wall" else (s * long / n / 10, w / 10) for s, (w, h) in ((i, p), (i, q), (i + 1, q), (i + 1, p))]
                    if xp.cross(c[1] - c[0], c[2] - c[0]) @ xp.array(up, float) < 0:
                        c, u = c[::-1], u[::-1]
                    k = [0, 1, 2, 0, 2, 3]
                    self.rows.setdefault(("tunnel", name), []).append((xp.array(c)[k], xp.tile(xp.array(up, float), (6, 1)), xp.array(u, float)[k]))

            name = self.material(*self.tube_picture("floor"), [1, 1, 1, 1], False, True)
            for p, out in ((a, -x), (b, x)):                     # the way can lie half a foot over the street: the step gets a front
                c = [p + y * w + xp.array([0, 0, h]) for w, h in ((-W, 0), (W, 0), (W, -.6), (-W, -.6))]
                c = c[::-1] if xp.cross(c[1] - c[0], c[2] - c[0]) @ out < 0 else c
                self.rows.setdefault(("tunnel", name), []).append((xp.array(c)[k], xp.tile(out, (6, 1)), xp.array([(q @ y / 10, q[2] / 10) for q in c])[k]))

    def tube_picture(self, part):
        from panda3d.core import Filename, TexturePool
        f = TUNNEL_PICTURES[part]
        t = TexturePool.loadTexture(Filename(f)) if os.path.isfile(os.path.join(self.w.root, f)) else None
        if t is None:
            self.w.missing["picture " + f] += 1
        return (t,)

    def geoms(self, np, area, laid):
        from panda3d.core import BillboardEffect, ColorAttrib, ColorScaleAttrib, CullFaceAttrib, Geom, GeomEnums, GeomPrimitive, GeomVertexArrayFormat, GeomVertexFormat, InternalName, TexMatrixAttrib, TextureAttrib, Thread, TransparencyAttrib
        node, base, M = np.node(), np.getNetState(), mat(np.getMat(self.w.top))
        if any(p.node().hasEffect(BillboardEffect.getClassType()) for p in np.getAncestors()):
            self.count["parts that always turn to the player, now they stand still"] += 1
        for i in range(node.getNumGeoms()):
            g = node.getGeom(i)
            if g.getPrimitiveType() != Geom.PTPolygons:
                self.count["lines and points left out"] += 1
                continue
            st = base.compose(node.getGeomState(i))
            tex, name, stage = None, InternalName.getTexcoord(), None
            ta = st.getAttrib(TextureAttrib)
            if ta and not ta.hasAllOff() and ta.getNumOnStages():
                stage = ta.getOnStage(0)
                tex, name = ta.getOnTexture(stage), stage.getTexcoordName()
                self.count["second pictures left out"] += ta.getNumOnStages() - 1
            if tex and re.search(r"(?i)drop.?shadow", tex.getName() + tex.getFilename().getBasename()):
                continue
            vd = g.getVertexData().animateVertices(True, Thread.getCurrentThread())
            f = GeomVertexArrayFormat()
            f.addColumn(InternalName.getVertex(), 3, GeomEnums.NT_float32, GeomEnums.C_point)
            f.addColumn(InternalName.getNormal(), 3, GeomEnums.NT_float32, GeomEnums.C_normal)
            f.addColumn(name, 2, GeomEnums.NT_float32, GeomEnums.C_texcoord)
            f.addColumn(InternalName.getColor(), 4, GeomEnums.NT_float32, GeomEnums.C_color)
            has = vd.getFormat()
            has_n, has_c = has.hasColumn(InternalName.getNormal()), has.hasColumn(InternalName.getColor())
            a = xp.frombuffer(bytes(vd.convertTo(GeomVertexFormat.registerFormat(GeomVertexFormat(f))).getArray(0).getHandle().getData()), "<f4").reshape(-1, 12).astype(float)
            tri = []
            for k in range(g.getNumPrimitives()):
                p = g.getPrimitive(k).decompose()
                if not isinstance(p, GeomPrimitive) or p.getNumVerticesPerPrimitive() != 3:
                    continue
                if p.isIndexed():
                    raw = bytes(p.getVertices().getHandle().getData())
                    t = {GeomEnums.NT_uint8: "u1", GeomEnums.NT_uint16: "<u2", GeomEnums.NT_uint32: "<u4"}[p.getIndexType()]
                    tri.append(xp.frombuffer(raw, t).astype(xp.int64).reshape(-1, 3))
                else:
                    tri.append(xp.arange(p.getFirstVertex(), p.getFirstVertex() + p.getNumVertices()).reshape(-1, 3))
            if not tri:
                continue
            tri = xp.concatenate(tri)
            v = a[:, :3] @ M[:3, :3] + M[3, :3]
            t = v[tri]
            fn = xp.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            size = length(fn)
            ok = size > 1e-9
            tri, fn = tri[ok], fn[ok] / size[ok][:, None]
            if not len(tri):
                continue
            det = xp.linalg.det(M[:3, :3])
            cf = st.getAttrib(CullFaceAttrib)
            both = bool(cf and cf.getEffectiveMode() == CullFaceAttrib.MCullNone)
            if (det < 0) != bool(cf and cf.getEffectiveMode() == CullFaceAttrib.MCullCounterClockwise):      # a mirrored part shows its back otherwise
                tri, fn = tri[:, ::-1], -fn
            if has_n:
                n = a[:, 3:6] @ xp.linalg.inv(M[:3, :3]).T
                ln = length(n)
                n = n / xp.maximum(ln, 1e-9)[:, None]
                has_n = bool((ln > 1e-6).all())
            pos, uv, col = v[tri].reshape(-1, 3), a[:, 6:8][tri].reshape(-1, 2), a[:, 8:12][tri].reshape(-1, 4)
            nn = n[tri].reshape(-1, 3) if has_n else fn.repeat(3, 0)
            if laid:
                pos = pos + fn.repeat(3, 0) * OUT * laid
            tm = st.getAttrib(TexMatrixAttrib)
            if tm and stage and tm.hasStage(stage):
                m = mat(tm.getMat(stage))
                uv = uv @ m[:2, :2] + m[3, :2]
            ca, cs = st.getAttrib(ColorAttrib), st.getAttrib(ColorScaleAttrib)
            if ca and ca.getColorType() == ColorAttrib.TFlat:
                col[:] = [float(x) for x in ca.getColor()]
            elif ca and ca.getColorType() == ColorAttrib.TOff or not has_c:
                col[:] = 1
            if cs and cs.hasScale():
                col = xp.minimum(col * [float(x) for x in cs.getScale()], 1)
            tr = st.getAttrib(TransparencyAttrib)
            see = tr is not None and tr.getMode() != TransparencyAttrib.MNone
            for some, c, pic in self.painted(tex, col, uv, size[ok].sum() / 2):
                if see and c[3] < .02:
                    self.count["fully see-through shapes left out"] += 1
                    continue
                m = self.material(tex, c, see, both, pic)
                self.rows.setdefault((area, m), []).append((pos[some], nn[some], uv[some]))

    def painted(self, tex, col, uv, area):
        """corners with colours of their own -> [(corners, one colour, picture or None)]. A picture that is used only once gets the paint
        itself; a repeated one is cut into a few shades"""
        every = slice(None)
        if abs(col - col[0]).max() <= .06 or area < SMALL and abs(col - col.mean(0)).max() < .5:
            return [(every, [float(x) for x in col.mean(0)], None)]
        if tex and uv.min() > -.02 and uv.max() < 1.02:
            t = uv.reshape(-1, 3, 2)
            d, e = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0]
            if abs(d[:, 0] * e[:, 1] - d[:, 1] * e[:, 0]).sum() / 2 > .3:
                pic = self.bake(tex, col.reshape(-1, 3, 4), t)
                if pic:
                    self.count["pictures with the paint of the corners"] += 1
                    return [(every, [1.0, 1.0, 1.0, float(col[:, 3].mean())], pic)]
        mid = col.reshape(-1, 3, 4).mean(1)
        shade, at = xp.unique(xp.rint(mid * 5), axis=0, return_inverse=True)
        at = at.reshape(-1).repeat(3)
        self.count["shapes cut into shades"] += 1
        return [(at == i, [float(x) for x in col[at == i].mean(0)], None) for i in range(len(shade))]

    def bake(self, tex, col, t):
        """the picture times the paint, or None when two parts of the shape use the same place of it with different paint"""
        path, _soft = self.file_of(tex)
        if not path:
            return None
        from PIL import Image
        with Image.open(os.path.join(self.folder, path)) as im:
            a = xp.asarray(im.convert("RGBA"), float)
        h, w = a.shape[:2]
        paint, full, clash = xp.ones((h, w, 3)), xp.zeros((h, w), bool), 0
        for uv, c in zip(t, col):
            q = uv * (w, -h) + (0, h) - .5                       # panda counts pictures from below
            lo, hi = xp.maximum(xp.floor(q.min(0)).astype(int), 0), xp.minimum(xp.ceil(q.max(0)).astype(int) + 1, (w, h))
            x, y = xp.meshgrid(xp.arange(lo[0], hi[0]), xp.arange(lo[1], hi[1]))
            d = (q[1, 1] - q[2, 1]) * (q[0, 0] - q[2, 0]) + (q[2, 0] - q[1, 0]) * (q[0, 1] - q[2, 1])
            if abs(d) < 1e-9 or not x.size:
                continue
            i = ((q[1, 1] - q[2, 1]) * (x - q[2, 0]) + (q[2, 0] - q[1, 0]) * (y - q[2, 1])) / d
            k = ((q[2, 1] - q[0, 1]) * (x - q[2, 0]) + (q[0, 0] - q[2, 0]) * (y - q[2, 1])) / d
            on = (i > -.001) & (k > -.001) & (i + k < 1.001)
            v = (i[..., None] * c[0, :3] + k[..., None] * c[1, :3] + (1 - i - k)[..., None] * c[2, :3])[on]
            clash += int((abs(paint[y[on], x[on]] - v).max(1) > .12)[full[y[on], x[on]]].sum())
            paint[y[on], x[on]], full[y[on], x[on]] = v, True
        if clash > .03 * full.sum():
            return None
        for _ in range(8):                                       # a rim, so that no seam shows when the picture gets smaller
            for ax, by in ((0, 1), (0, -1), (1, 1), (1, -1)):
                f = xp.roll(full, by, ax) & ~full
                paint[f] = xp.roll(paint, by, ax)[f]
                full |= f
        a[..., :3] *= paint.clip(0, 1)
        out = self.new + "/%s_painted_%d.png" % (re.sub(r"[^A-Za-z0-9_]+", "_", os.path.splitext(os.path.basename(path))[0]), len(self.mats))
        os.makedirs(os.path.join(self.folder, self.new), exist_ok=True)
        Image.fromarray(xp.rint(a).astype(xp.uint8)).save(os.path.join(self.folder, out))
        return out

    def material(self, tex, c, see, both, pic=None):
        c = [round(round(min(1, max(0, x)) * 16) / 16, 4) for x in c]      # colours that nobody can tell apart are one material
        path, soft = self.file_of(tex) if tex else (None, None)
        path = pic or path
        kind = "OPAQUE" if not see else "BLEND" if c[3] < .95 or soft == "soft" else "MASK" if soft == "holes" else "OPAQUE"
        if kind != "BLEND":
            c[3] = 1.0
        key = (path, tuple(c), kind)
        if key not in self.mats:
            stem = os.path.splitext(os.path.basename(path))[0] if path else "plain"
            tint = "" if min(c) == 1 else "_%02x%02x%02x%s" % (*(round(x * 255) for x in c[:3]), "%02x" % round(c[3] * 255) if c[3] < 1 else "")
            name = re.sub(r"[^A-Za-z0-9_]+", "_", stem) + tint + {"OPAQUE": "", "MASK": "_cutout", "BLEND": "_glass"}[kind]
            have = {m["name"] for m in self.mats.values()}
            k, i = name, 1
            while name in have:
                i += 1
                name = "%s_%d" % (k, i)
            self.mats[key] = {"name": name, "picture": path, "colour": c, "alpha": kind, "missing": tex is not None and path is None, "asked": str(tex.getFullpath() or tex.getName()) if tex else None}
        return self.mats[key]["name"]

    def file_of(self, tex):
        """(picture beside the glTF, "solid" | "holes" | "soft")"""
        k = tex.this
        if k not in self.made:
            from panda3d.core import Filename, PNMImage
            f, got = Filename(tex.getFullpath()).toOsSpecific(), None
            if f and not tex.hasAlphaFullpath() and f.lower().endswith((".png", ".jpg")) and os.path.isfile(f):
                got = os.path.relpath(f, self.folder)
                got = None if got.startswith("..") else got
            p = PNMImage()
            if tex.hasRamImage() or tex.reload():
                tex.store(p)
            stem = os.path.splitext(os.path.basename(f))[0] if f else ""
            snow = p.isValid() and "grass" in stem.lower() and p.getAverageGray() > .95
            if snow and os.path.isfile(os.path.join(self.folder, GRASS)):
                self.count["snow turned into grass again: " + stem] += 1
                self.made[k] = GRASS, "solid"
                return self.made[k]
            if p.isValid() and (SNOWED.search(stem) or stem in SNOWY_PART) and os.path.isfile(f):
                from PIL import Image
                with Image.open(f) as im:
                    a = xp.asarray(im.convert("RGB"), float) / 255
                lone = xp.clip(1 - (a.max(2) - a.min(2)) / .12, 0, 1)[..., None]      # 1 = grey, 0 = has a colour of its own
                x0, y0, x1, y1 = SNOWY_PART.get(stem, (0, 0, 1, 1))
                here = xp.zeros_like(lone)
                here[round(y0 * len(a)):round(y1 * len(a)), round(x0 * a.shape[1]):round(x1 * a.shape[1])] = 1
                lone = lone * here
                a = a * (1 - lone + lone * xp.array(GREEN))
                got = self.new + "/%s_green.png" % stem
                os.makedirs(os.path.join(self.folder, self.new), exist_ok=True)
                Image.fromarray(xp.rint(a.clip(0, 1) * 255).astype(xp.uint8)).save(os.path.join(self.folder, got))
                self.count["grey grass coloured by this tool: " + stem] += 1
            if p.isValid():
                if got is None:                                  # fonts and joined pictures live only in memory
                    got = os.path.join(self.new, re.sub(r"[^A-Za-z0-9_]+", "_", tex.getName() or "picture") + "_%d.png" % len(self.made))
                    os.makedirs(os.path.join(self.folder, self.new), exist_ok=True)
                    p.write(Filename.fromOsSpecific(os.path.join(self.folder, got)))
                self.made[k] = got.replace(os.sep, "/"), alpha_kind(p)
            else:
                self.made[k] = None, None
        return self.made[k]

    def write(self, path):
        from PIL import Image
        j = {"asset": {"version": "2.0", "generator": "Blackwing bw_port panda_read"}, "scene": 0, "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "images": [], "textures": [], "accessors": [], "bufferViews": [], "buffers": []}
        buf, num = bytearray(), {}

        def acc(a, kind, box=False):
            j["bufferViews"].append({"buffer": 0, "byteOffset": len(buf), "byteLength": a.nbytes})
            buf.extend(a.tobytes())
            r = {"bufferView": len(j["bufferViews"]) - 1, "componentType": 5125 if a.dtype.kind == "u" else 5126, "count": a.shape[0], "type": kind}
            if box:
                r.update(min=a.min(0).tolist(), max=a.max(0).tolist())
            j["accessors"].append(r)
            return len(j["accessors"]) - 1
        for m in self.mats.values():
            p = {"baseColorFactor": [x ** 2.2 for x in m["colour"][:3]] + [m["colour"][3]], "metallicFactor": 0.0, "roughnessFactor": 1.0}
            if not m["picture"] and not m["missing"]:            # a plain colour is right as it is: it gets a small picture of its own
                m["picture"] = self.new + "/%s.png" % m["name"]
                os.makedirs(os.path.join(self.folder, self.new), exist_ok=True)
                Image.new("RGBA", (16, 16), tuple(round(255 * x) for x in m["colour"])).save(os.path.join(self.folder, m["picture"]))
                p["baseColorFactor"] = [1, 1, 1, 1]
            if m["picture"]:
                j["images"].append({"uri": m["picture"].replace("%", "%25").replace(" ", "%20").replace("#", "%23")})
                j["textures"].append({"source": len(j["images"]) - 1})
                p["baseColorTexture"] = {"index": len(j["textures"]) - 1}
            num[m["name"]] = len(j["materials"])
            j["materials"].append(dict({"name": m["name"], "alphaMode": m["alpha"], "doubleSided": True, "pbrMetallicRoughness": p}, **({"alphaCutoff": .5} if m["alpha"] == "MASK" else {})))
        tris = 0
        for (area, m), parts in self.rows.items():
            v, n, u = (xp.concatenate([p[i] for p in parts]) for i in range(3))
            v, n = v[:, [0, 2, 1]] * (1, 1, -1), n[:, [0, 2, 1]] * (1, 1, -1)      # Z up -> Y up
            u = u * (1, -1) + (0, 1)
            tris += len(v) // 3
            j["meshes"].append({"name": "%s_%s" % (area, m), "primitives": [{"attributes": {"POSITION": acc(v.astype("<f4"), "VEC3", True), "NORMAL": acc(n.astype("<f4"), "VEC3"), "TEXCOORD_0": acc(u.astype("<f4"), "VEC2")},
                                                                         "indices": acc(xp.arange(len(v)).astype("<u4"), "SCALAR"), "material": num[m]}]})
            j["nodes"].append({"name": "%s_%s" % (area, m), "mesh": len(j["meshes"]) - 1})
            j["scenes"][0]["nodes"].append(len(j["nodes"]) - 1)
        if self.clip:
            v = xp.concatenate(self.clip)
            t = v.reshape(-1, 3, 3)
            n = xp.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
            ok = length(n) > 1e-6
            v, n = t[ok].reshape(-1, 3), (n[ok] / length(n[ok])[:, None]).repeat(3, 0)
            v, n = v[:, [0, 2, 1]] * (1, 1, -1), n[:, [0, 2, 1]] * (1, 1, -1)
            j["materials"].append({"name": CLIP, "alphaMode": "BLEND", "doubleSided": True, "pbrMetallicRoughness": {"baseColorFactor": [1, 0, 0, .2], "metallicFactor": 0.0, "roughnessFactor": 1.0}})
            j["meshes"].append({"name": CLIP, "primitives": [{"attributes": {"POSITION": acc(v.astype("<f4"), "VEC3", True), "NORMAL": acc(n.astype("<f4"), "VEC3"), "TEXCOORD_0": acc(xp.zeros((len(v), 2), "<f4"), "VEC2")},
                                                              "indices": acc(xp.arange(len(v)).astype("<u4"), "SCALAR"), "material": len(j["materials"]) - 1}]})
            j["nodes"].append({"name": CLIP, "mesh": len(j["meshes"]) - 1})
            j["scenes"][0]["nodes"].append(len(j["nodes"]) - 1)
        name = os.path.splitext(os.path.basename(path))[0] + ".bin"
        with open(os.path.join(self.folder, name), "wb") as f:
            f.write(buf)
        j["buffers"] = [{"uri": name, "byteLength": len(buf)}]
        with open(path, "w", encoding="utf-8") as f:
            json.dump(j, f)
        return tris


def alpha_kind(p):
    """how see-through a picture is: solid, holes (a leaf, a fence) or soft (glass, smoke)"""
    if not p.hasAlpha():
        return "solid"
    x, y = max(1, p.getXSize() // 64), max(1, p.getYSize() // 64)
    a = xp.array([p.getAlpha(i, k) for i in range(0, p.getXSize(), x) for k in range(0, p.getYSize(), y)])
    if (a > .98).mean() > .995:
        return "solid"
    return "soft" if ((a > .15) & (a < .85)).mean() > .4 else "holes"


length = lambda v: xp.linalg.norm(v, axis=1)


def mat(m):
    k = 3 if "3" in type(m).__name__ else 4
    return xp.array([[m.getCell(r, c) for c in range(k)] for r in range(k)], float)


def build(root, path, layout):
    with open(layout, encoding="utf-8") as f:
        lay = json.load(f)
    w = World(os.path.realpath(root))
    b = Bake(w, os.path.dirname(os.path.realpath(path)), os.path.splitext(os.path.basename(path))[0])
    rows, only = [], lay.get("only_places")
    floors = {}
    for a in lay["areas"]:
        n = w.area(a)
        if only:
            floors[a["name"]] = b.floors(n)
        else:
            b.run(n, a["name"])
            b.walls(n)
        rows.append(a["name"])
        n.removeNode()
    if only:                                                     # quick: where things stand, for the stitching
        with open(os.path.splitext(path)[0] + ".places.json", "w", encoding="utf-8") as f:
            json.dump({"areas": rows, "places": w.places, "floors": floors}, f)
        return
    if b.rows:
        b.shores()
        b.tidy(lay.get("tubes") or [], lay.get("cover") or {})
    b.rows = {k: q for k, q in b.rows.items() if sum(len(p[0]) for p in q)}
    if not b.rows:
        sys.exit("STOPPED: nothing to draw in " + ", ".join(rows))
    tris = b.write(path)
    v = xp.concatenate([p[0] for q in b.rows.values() for p in q])
    rep = {"areas": rows, "triangles": tris, "unseen_walls": sum(len(c) for c in b.clip) // 3, "materials": len(b.mats), "bounds": [v.min(0).tolist(), v.max(0).tolist()], "missing": dict(w.missing.most_common()), "left_out": dict(b.count), "unknown_words": dict(w.warn),
           "see_through": {k: sorted(m["name"] for m in b.mats.values() if m["alpha"] == k) for k in ("MASK", "BLEND")}, "pictures_missing": sorted({m["asked"] for m in b.mats.values() if m["missing"]}), "places": w.places}
    with open(os.path.splitext(path)[0] + ".report.json", "w", encoding="utf-8") as f:
        json.dump(rep, f, indent=1)
    print("%s: %d triangles, %d materials, %d kinds missing" % (os.path.basename(path), tris, len(b.mats), len(w.missing)))


if __name__ == "__main__":
    {"extract": extract, "build": build}[sys.argv[1]](*sys.argv[2:])
