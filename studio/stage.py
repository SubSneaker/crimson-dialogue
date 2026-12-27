"""The 3D stage of the Cutscenes tab (CONTRACT.md 6z), EXPERIMENTAL: a quick, simple picture of a cutscene made from the user's
own game files. It says who stands where, moves how, what the cameras see (scene), and hands out bodies, things, land and
animations in small packs the web page can draw. Everything is only read; animations the user brings along are kept in
<data>\\stage (stagefit.py fits them to a body).

How a pack looks is told in stagepack.py; the bodies and things are made by stagebody.py.
"""
import hashlib
import json
import os
import re
import shutil
import threading

import numpy as np

import cutedit
import stagebody
import stagefiles
import stageown
import stagepack
import stageworld
import stagepose
from cutedit import SECOND, end, secs, start
from cutscenes import CutscenesError
from motionfiles import MotionError
from sceneio import Obj
from stagemath import mat_of
from stagepack import pack
from stageio import StageError

PACKS = 6                             # goes up when the packs of bodies, things or places are made differently
KEEP = 1 << 30                        # bytes of packs kept on the disk
# what people type, and what the game's animations are called instead
SAME = {"sitting": ["sit"], "sit": ["chair"], "talking": ["talk"], "talk": ["speak", "dialog"], "speak": ["talk"], "speaking": ["talk"], "standing": ["std", "stand"], "stand": ["std"], "walking": ["walk"], "running": ["run"],
        "lying": ["lie", "down", "coma"], "lie": ["coma"], "sleep": ["doze", "coma"], "sleeping": ["sleep", "doze", "coma"], "sad": ["cry", "mourn", "grief"], "cry": ["sad", "mourn"], "crying": ["cry", "sad"], "angry": ["anger", "rage"],
        "afraid": ["scary", "panic", "fear"], "scared": ["scary", "panic"], "fear": ["scary", "panic"], "hurt": ["injury", "pain"], "injured": ["injury", "abn"], "pain": ["injury"], "drinking": ["drink", "drunk"], "drink": ["drunk", "bottle"], "drunken": ["drunk"],
        "eating": ["eat"], "eat": ["dish", "banquet"], "praying": ["pray"], "kneel": ["knee", "pray", "beg"], "kneeling": ["kneel", "knee", "beg"], "begging": ["beg"], "fight": ["battle", "att"], "fighting": ["battle", "att"], "attack": ["att"], "wait": ["idle"], "waiting": ["idle"],
        "idle": ["loop"], "lean": ["wall"], "leaning": ["lean"], "wave": ["hello"], "greet": ["hello", "bow"], "laugh": ["smile", "happy"], "laughing": ["laugh", "happy"], "jumping": ["jump"], "riding": ["ride", "prh"], "swimming": ["swim"], "guarding": ["guard"], "listening": ["listen"],
        "look": ["search"], "looking": ["look", "search"], "point": ["aim"], "dead": ["death", "corpse", "die"], "die": ["death"], "dance": ["bard", "festival"], "book": ["read"], "reading": ["read", "book"], "cough": ["sick"], "drunk": ["drink"]}
NOT_THINGS = re.compile(r"^(fx_|camera|pivot|empty|spline|volume|aimove|effect|light|sound|dummy|null|target|vfx)", re.I)


# ------------------------------------------------------------------------------------------------- the scene as data

def _r(v, n=4): return [round(float(x), n) for x in v]


def _anim(d):
    a = d.child("_animationName")
    p = (a["_path"] or "").lower().lstrip("/") if a is not None else ""
    return re.sub(r"\.paa$", "", p)


class Stage:
    """One cutscene (a cutedit.Scene) told as people, things and cameras; times are seconds from the start of a part."""

    def __init__(self, scene, files):
        self.s, self.files = scene, files

    def _keys(self, segs, a, b, early=0.0, prop=None, none=0.0):
        """The curve in some pieces of a track around [a, b): [keys of the first channel, of the second, of the third];
        a key = [second, value, slope before, slope after, 0 curved / 1 straight / 2 stays]. early: the first moment needed (<= 0);
        prop: only the curves of this property (an event can have several); none: what a key without a value means."""
        ch = [[], [], []]
        for seg in sorted(segs, key=start):
            at = round((start(seg) - a) / SECOND, 3)
            for kl in seg.items("_childNodeList"):
                c = kl.get("_channelIndex") or 0
                if c > 2 or "KeyFrame" not in kl.name or prop and kl["_propertyName"] != prop: continue
                n = len(ch[c])
                for k in kl.items("_childNodeList"):
                    mode = k.get("_interpolationMode")
                    ch[c].append([round((start(k) - a) / SECOND, 3), round(float(k.get("_value", none)), 5), round(float(k.get("_innerTangent") or 0.0), 5),
                                  round(float(k.get("_outerTangent") or 0.0), 5), 2 if "Bool" in k.name else 0 if mode is None else 1 if mode == 1 else 2 if mode == 0 else 0])
                if len(ch[c]) > n:                                    # a piece of the track: it begins with its first value, and its last one stays
                    if ch[c][n][0] > at: ch[c].insert(n, [at, ch[c][n][1], 0.0, 0.0, 2])
                    ch[c][-1][4] = 2
        n = (b - a) / SECOND
        for i, ks in enumerate(ch):                                  # only what this part needs, with one key on each side
            lo = max([j for j, k in enumerate(ks) if k[0] <= early] or [0]); hi = min([j for j, k in enumerate(ks) if k[0] >= n] or [len(ks) - 1])
            ks = ks[lo:hi + 1]
            if len(ks) > 1 and all(k[1] == ks[0][1] and not k[2] and not k[3] for k in ks): ks = [ks[0][:4] + [2]]
            ch[i] = ks
        return ch

    def _curve(self, track, a, b, early=0.0):
        """{"_position": [keys of x, of y, of z], "_rotation": ...} of the place track right under `track` around [a, b)."""
        for t, up in self.s.tracks():
            if t.name == "SequencerTransformTrackNode" and up and up[-1] is track:
                return {prop["_propertyName"]: self._keys(prop.items("_childNodeList"), a, b, early) for prop in t.items("_childNodeList")}
        return {}

    def _place(self, track, a, b, early=0.0):
        c, i = self._curve(track, a, b, early), track["_initTransform"]
        out = {}
        if i and len(i) == 10: out["init"] = {"p": _r(i[7:10]), "q": _r(i[3:7], 5), "s": round(float(i[0]), 4)}
        if any(c.get("_position", [])): out["p"] = c["_position"]
        if any(c.get("_rotation", [])): out["r"] = c["_rotation"]
        size = (c.get("_scale") or [[]])[0]
        if len(size) > 1 or size and abs(size[0][1] - out.get("init", {}).get("s", 1.0)) > .001: out["s"] = size
        return out

    def _segs(self, track, a, b):
        return [(dict(t=secs(start(s) - a), d=secs(end(s) - start(s))), s.child("_eventData")) for s in self.s.segments(track, a, b) if s.child("_eventData") is not None]

    def _attached(self, track, a, b):
        out = []
        for t, up in self.s.event_tracks("GameAttachEventData"):
            if up and up[-1] is track:
                out += [dict(e, to=d["_targetControlTargetId"], bone=d["_targetObjectBoneName"] or "", mine=d["_attachMyBoneName"] or "", rule=d["_attachRule"] or 0)
                        for e, d in self._segs(t, a, b) if d["_targetControlTargetId"]]
        return out

    def _shown(self, track, a, b, here=None):
        """How much of somebody or something is to be seen, as a curve from 0 to 1; [] = always. A person is faded in and out by an
        event with a curve of its own, a thing is switched on and off. here: the first moment (s) the person does something."""
        if track.name == "SpawnableSceneObjectTrackNode":
            t = next((t for t, up in self.s.tracks() if t["_propertyName"] == "_isEnabled" and up and up[-1] is track), None)
            ks = self._keys(t.items("_childNodeList"), a, b, none=1)[0] if t is not None else []
        else:
            ks = []
            for t, up in self.s.event_tracks("GameCharacterActorOpacityEventData"):
                if not up or up[-1] is not track: continue
                for seg in self.s.segments(t, a, b):
                    own = self._keys([seg], a, b, (start(seg) - a) / SECOND, "_opacity")[0]
                    if not own and seg.child("_eventData") is not None:      # without a curve: the event's own value
                        own = [[round((start(seg) - a) / SECOND, 3), round(float(seg.child("_eventData").get("_opacity", 1.0)), 5), 0.0, 0.0, 2]]
                    ks += own
            ks.sort(key=lambda k: k[0])
            if ks and ks[0][0] > 0 and here is not None and here < ks[0][0]: ks.insert(0, [0.0, 1.0, 0.0, 0.0, 2])       # nothing said yet: there
        return [] if all(k[1] == 1 for k in ks) else ks

    def _fov(self, cam, a, b):
        """(how wide a camera sees during a shot, in degrees, [the keys of a zoom])."""
        for t, up in self.s.tracks():
            if t["_propertyName"] == "_fovDegree" and cam in up:
                segs = [s for s in t.items("_childNodeList") if min(end(s), b) - max(start(s), a) > (b - a) / 2]
                ks = self._keys(segs, a, b)[0] if segs else []
                if ks and all(1 < k[1] < 170 for k in ks): return ks[0][1], ks if len(ks) > 1 else []
        seg = self.s.lens(cam, a, b)[0]
        name = seg.child("_eventData")["_cameraParameterPresetName"] if seg is not None else ""
        m = re.search(r"fov_?(\d+)", name or "", re.I)
        if m: return float(m.group(1)), []

        def inside(o, deep=0):
            if o.field("_fovDegree") is not None and o.get("_fovDegree"): return float(o["_fovDegree"])
            for x in o.children() if deep < 4 else ():
                v = inside(x, deep + 1)
                if v: return v
            return 0
        src = cam["_sourceSceneObject"]
        return (inside(src) if isinstance(src, Obj) else 0) or 35.0, []

    def part(self, p):
        s, a, b = self.s, p["a"], p["b"]
        ids = {t["_controlTargetId"]: t for t, _u in s.tracks() if t.field("_controlTargetId") is not None and t["_controlTargetId"]}
        people, things, cams, shots = [], [], {}, []
        for w in s.actors():
            d = w.child("_actorTrackNodeData")
            if d is None: continue
            e = {"id": w["_nodeId"], "ctl": w["_controlTargetId"] or 0, "name": w["_nameForEditor"] or "", "place": self._place(w, a, b),
                 "shown": [], "attached": self._attached(w, a, b)}
            if w.name != "CharacterActorTrackNode":
                f = self.files.gimmick(d["_gimmickKey"]) if d["_gimmickKey"] else ""
                if f and not NOT_THINGS.match(f.rsplit("/", 1)[-1]) and not NOT_THINGS.match(e["name"]): things.append(dict(e, file=f))
                continue
            key = d["_spawnCharacterKey"] or 0
            e.update(key=key, you="CurrentControl" in d.name, scale=round(float(w["_boneScaleForMoveControlBone"] or 0), 4), moves=[], faces=[], emotions=[], known=key in self.files.looks())
            for t, up in s.tracks():
                if s.actor_of(up) is not w: continue
                kind = t["_eventDataMetaName"]
                if kind in ("GameBodyAnimationEventData", "GameFaceAnimationEventData"):
                    e["moves" if "Body" in kind else "faces"] += [
                        dict(x, file=_anim(v), off=round(float(v["_startOffset"] or 0), 4), speed=round(float(v.get("_playSpeed", 1.0)), 3), loop=bool(v.get("_isLoop", 1)),
                             blend=round(float(v["_startBlendingTime"] or 0), 3), rel=bool(v.get("_useRelativeMoveControlBoneTransform", 0) or 0)) for x, v in self._segs(t, a, b) if _anim(v)]
                elif kind == "GameEmotionAnimationEventData":
                    e["emotions"] += [dict(x, name=v["_emotionAnimationName"] or "normal") for x, v in self._segs(t, a, b)]
            for k in ("moves", "faces"): e[k].sort(key=lambda x: x["t"])
            # an animation goes on from where the person stands when it begins, which can be before this part
            if e["moves"] and e["moves"][0]["t"] < 0: e["place"] = self._place(w, a, b, e["moves"][0]["t"])
            if e["faces"] and not e["moves"] and e["known"]:          # only the face is told: they just stand there
                try: usual = self.files.standing(self.files.motion_folder(self.files.person(key)["skeleton"]))
                except StageError: usual = None
                if usual: e["moves"] = [{"t": 0.0, "d": secs(b - a), "file": usual, "off": 0.0, "speed": 1.0, "loop": True, "blend": 0.0, "rel": False, "usual": True}]
            # the game keeps everybody on the floor, whatever height the scene says, except while this switch is off
            t = next((t for t, up in s.tracks() if t["_propertyName"] == "_attachTerrain" and up and up[-1] is w), None)
            ks = self._keys(t.items("_childNodeList"), a, b, none=1)[0] if t is not None else []
            if any(k[1] < .5 for k in ks): e["floor"] = ks
            e["shown"] = self._shown(w, a, b, min([x["t"] for x in e["moves"] + e["faces"]] or [0]))
            if e["moves"] or e["faces"]: people.append(e)
        for t, _up in s.tracks():
            if t.name != "SpawnableSceneObjectTrackNode": continue
            src = t["_sourceSceneObject"]
            f = src.name.lower().lstrip("/") if isinstance(src, Obj) else ""
            n = t["_nameForEditor"] or ""
            if ".prefab" not in f or t.get("_isMute") or NOT_THINGS.match(n) or "/fx" in f or "effect/" in f: continue
            e = {"id": t["_nodeId"], "ctl": t["_controlTargetId"] or 0, "name": re.sub(r"\.prefab.*$", "", n), "file": f, "place": self._place(t, a, b), "attached": self._attached(t, a, b), "shown": self._shown(t, a, b)}
            if not e["shown"] or any(k[1] for k in e["shown"]): things.append(e)          # not what is off all the time
        for seg, _t in s.shots(a, b):
            d = seg.child("_eventData")
            cam = d["_controlTargetId"] if d is not None else None
            if cam not in ids: continue
            f = max(start(seg), a); u = min(end(seg), b)
            if cam not in cams: cams[cam] = dict(self._place(ids[cam], a, b), attached=self._attached(ids[cam], a, b))
            fov, zoom = self._fov(ids[cam], f, u)
            shots.append(dict({"t": secs(f - a), "d": secs(u - f), "cam": cam, "fov": fov}, **({"zoom": [[round(k[0] + secs(f - a), 3)] + k[1:] for k in zoom]} if zoom else {})))
        # a camera can go along with an object nobody sees: only its place is needed
        to, known, carriers = {x["to"] for c in cams.values() for x in c["attached"]}, {w["ctl"] for w in people + things}, []
        for t, _up in s.tracks():
            if t["_controlTargetId"] in to - known: known.add(t["_controlTargetId"]); carriers.append({"ctl": t["_controlTargetId"], "place": self._place(t, a, b), "attached": self._attached(t, a, b)})
        return {"name": p["name"], "length": secs(b - a), "people": people, "things": things, "carriers": carriers, "cameras": cams, "shots": shots,
                "cuts": [[round(x / 60, 3), round(y / 60, 3)] for x, y in s._skips(p)]}

    def world(self):
        """(place in the world, its 3x3 turn) of the scene, or None."""
        for o in self.s.q.objects("Sequencer"):
            t = o["_sequencerTransform"]
            if t and len(t) == 10 and any(t[7:10]): return [float(x) for x in t[7:10]], mat_of(t[3:7])
        return None


# ------------------------------------------------------------------------------------------------- animations

def moves(c):
    """The pack of an animation: for every bone the keys of its size, turn and place."""
    f, q, v, tr = [], [], [], []

    def add(h, wide, t):
        for ch in "RTS":
            if ch not in t: continue
            fr, a = t[ch]
            if ch == "S" and np.abs(a - 1).max() < 1e-3: continue
            tr.append([h, ch, int(wide), sum(map(len, f)), len(fr), sum(map(len, q)) if ch == "R" else sum(map(len, v))])
            f.append(fr); (q if ch == "R" else v).append(np.round(a * 32767) if ch == "R" else a)
    for h, t in c.tracks.items(): add(h, False, t)
    for h, t in c.wide.items(): add(h, True, t)
    z = lambda x, n: np.concatenate(x) if x else np.zeros((0, n))
    return pack({"what": "moves", "seconds": round(c.seconds, 4), "frames": c.frames, "tracks": tr}, f=("u2", z(f, 1)), q=("i2", z(q, 4)), v=("f", z(v, 3)))


# ------------------------------------------------------------------------------------------------- for the page

class StageApi:
    def __init__(self, app, cutscenes, error_cls, cache_dir):
        self.app, self.cutscenes, self.error = app, cutscenes, error_cls
        self.files = stagefiles.GameFiles(lambda: app.settings.get("gameDir"), cache_dir)
        self.own = stageown.Own(self.files, os.path.join(app.data_dir, "stage"))
        cutscenes.poses, app.library.motions = stagepose.Poses(self.files, self.own), self.own
        self.packs, self._packs_of = os.path.join(cache_dir, "stage-packs"), None
        self._mine, self._making, self._worlds = threading.Lock(), {}, threading.Lock()

    def kept(self, what, key, make):
        """A pack that takes a second to make: kept on the disk until the game's files (or this module) change."""
        self.files.db()
        now = hashlib.sha1(("%d %d %s" % (PACKS, stageworld.VERSION, self.files._stamp)).encode()).hexdigest()[:12]
        here = os.path.join(self.packs, now)
        if self._packs_of != now:
            for n in os.listdir(self.packs) if os.path.isdir(self.packs) else ():
                if n != now and re.fullmatch(r"[0-9a-f]{12}", n): shutil.rmtree(os.path.join(self.packs, n), ignore_errors=True)
            self._packs_of = now
        path = os.path.join(here, "%s-%s.bin" % (what, hashlib.sha1(str(key).encode()).hexdigest()[:16]))
        with self._mine: one = self._making.setdefault(path, threading.Lock())
        with one:                                                            # (asked for twice at the same time: made once)
            try:
                with open(path, "rb") as f: b = f.read()
                os.utime(path)                                               # (wanted again: the last to be thrown away)
                return b
            except OSError: pass
            b = make()
            try:
                os.makedirs(here, exist_ok=True)
                tmp = "%s.%d.tmp" % (path, threading.get_ident())
                with open(tmp, "wb") as f: f.write(b)
                os.replace(tmp, path)
                self._tidy(here)
            except OSError: pass                                             # it is only made again next time
            return b

    @staticmethod
    def _tidy(folder):
        """Not more than about a gigabyte: the packs that were not wanted for the longest time go."""
        got = sorted(((e.stat().st_mtime, e.stat().st_size, e.path) for e in os.scandir(folder) if e.name.endswith(".bin")), reverse=True); size = 0
        for _t, n, p in got:
            size += n
            if size > KEEP: os.remove(p)

    def made(self, what, key):
        """The pack of a character or a thing, made by a program of its own, or right here when that cannot run."""
        return self.kept(what, key, lambda: stagepack.elsewhere(what, key, self.files.game_dir(), self.files.cache_dir) or stagebody.MAKE[what](self.files, key))

    def _scene(self, cid, plain, changes=None):
        """The cutscene with the user's changes in it (or as the game has it, or with these changes), and its parts."""
        c = self.cutscenes
        name, nth = c.split(cid)
        files = c.game.files(name)[0]
        changes = c.active(cid) if changes is None else c.clean(changes)
        s = c.scene(name, files)
        problem = ""
        if not plain and changes:
            try:
                made = s.apply(changes).files()
                s = c.scene(name, made)
            except cutedit.CutError as x: problem = str(x); s = c.scene(name, files)
        if nth > len(s.cutscenes): raise StageError("This scene has no cutscene number %d." % nth)
        return s, s.cutscenes[nth - 1], problem

    def scene(self, cid, plain=False, changes=None):
        s, parts, problem = self._scene(cid, plain, changes)
        st = Stage(s, self.files)
        w = st.world()
        return {"id": cid, "parts": [st.part(p) for p in parts], "world": _r(w[0], 2) if w else None, "problem": problem}

    def world(self, cid):
        """What stands around the scene: the same for all changes of it."""
        s, parts, _p = self._scene(cid, True)
        st = Stage(s, self.files); w = st.world()
        if w is None: return pack({"what": "world", "pieces": [], "triangles": 0})
        # what is near people and cameras stays detailed: where they begin, to the metre
        first = lambda pl: [k[0][1] for k in pl["p"]] if pl.get("p") and all(pl["p"]) else (pl.get("init") or {}).get("p")
        parts = [st.part(p) for p in parts]
        spots = [first(x["place"]) for p in parts for x in p["people"]] + [first(c) for p in parts for c in p["cameras"].values() if not c["attached"]]
        spots = sorted({tuple(round(x) for x in q) for q in spots if q and max(map(abs, q)) < 60})[:400]
        with self._worlds: return self.made("world", json.dumps({"at": _r(w[0], 3), "turn": [_r(x, 6) for x in w[1]], "spots": spots}, separators=(",", ":")))

    def clip(self, path):
        if not re.fullmatch(r"[\w/().\- ]{3,300}", path or ""): raise StageError("Not an animation.")
        return moves(self.own.clip(path.lower()))

    def motions(self, words, key, like="", first=0):
        """Movements of the game for this character's body: what a search finds, 40 at a time."""
        folder = self.files.motion_folder(self.files.person(key)["skeleton"])
        if not self.files.motions([], folder, 1)[1] and like: folder = like.rpartition("/")[0]           # (an animal's can lie elsewhere)
        ask = [[w] + SAME.get(w, []) for w in re.findall(r"[a-z0-9]+", str(words or "").lower())[:8]]
        got, n = self.files.motions(ask, folder, 40, first)
        out = []
        for p in got:
            try: sec = round(self.own.clip(p).seconds, 1)
            except StageError: continue                                       # a kind that cannot be shown
            out.append({"file": p, "seconds": sec})
        return {"items": out, "total": n, "next": first + 40 if first + 40 < n else None}

    def is_raw(self, path): return path == "/api/stage/own/file"

    def add_own(self, name, data):
        try: return {"items": self.own.add(name, data)}
        except (MotionError, StageError) as x: raise self.error(400, str(x)) from None
        except OSError as x: raise self.error(500, "The animation could not be kept (%s)." % x) from None

    def handles(self, path): return path.startswith("/api/stage/")

    def route(self, method, path, q, body_):
        """JSON as a dict, a pack as bytes."""
        what = path[len("/api/stage/"):]
        try:
            if method == "GET":
                if what == "scene": return self.scene(q.get("id"), q.get("plain") == "1")
                if what == "world": return self.world(q.get("id"))
                if what == "person": return self.made("crowd" if q.get("crowd") else "person", int(q.get("key") or 0))
                if what == "thing": return self.made("thing", q.get("file") or "")
                if what == "clip": return self.clip(q.get("file"))
                if what == "motions": return self.motions(q.get("q"), int(q.get("key") or 0), (q.get("like") or "").lower(), max(0, int(q.get("start") or 0)))
                if what == "own": return {"items": self.own.list()}
            b = body_ if isinstance(body_, dict) else {}
            if method == "POST" and what == "scene": return self.scene(b.get("id"), changes=b.get("changes"))
            if method == "DELETE" and what == "own":
                used = {e["id"] for e in self.cutscenes.entries() if any(c.get("file") == "own/%s" % q.get("id") for c in e["changes"])}
                if used: raise self.error(409, "This animation is used in %s. Take that change back first." % ("a cutscene" if len(used) == 1 else "%d cutscenes" % len(used)))
                self.own.remove(q.get("id")); return {"items": self.own.list()}
        except StageError as x: raise self.error(404, str(x)) from None
        except MotionError as x: raise self.error(400, str(x)) from None
        except CutscenesError as x: raise self.error(400, str(x)) from None
        except cutedit.CutError as x: raise self.error(400, str(x)) from None
        except ValueError as x: raise self.error(400, str(x)) from None
        raise self.error(404, "Not found.")
