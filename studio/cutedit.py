"""Changes to a cutscene of the game (CONTRACT.md 6y). EXPERIMENTAL: the files it makes are whole and read back as they should,
but whether the game plays every change as meant is only known for what somebody has tried.

    s = Scene(paseq, paseqc, pastage)       the three files of one scene, as the game has them
    s.describe(2)                           its 2nd cutscene as plain data: shots, lines, faces, movements, sounds
    s.apply([change, ...])                  makes the changes; s.notes says what to know about them
    s.files()                               the three files with the changes in them

A change is plain data, with every time in seconds of the ORIGINAL cutscene, counted from the start of its part (a cutscene
can have several parts, "SCENE_1", "PLAY_2"). So the same list can be used again on new files after an update of the game: things
are found by their number and, when the game renumbered them, by what they are and when they come. What cannot be found any more
raises CutError, and that scene is then left as the game has it.

    {"op": "cut",  "part": P, "from": a, "to": b}               this stretch is not shown (the game's own way of cutting)
    {"op": "hold", "part": P, "at": t, "seconds": n}            n seconds more at this moment: people do their last seconds again at
                                                                normal speed, the camera stays, all after it comes later
    {"op": "shot", "shot": ref, "start": t, "lens": name, "picture": ref}     when it begins, how close, or another shot's picture
    {"op": "face", "who": ref, "part": P, "from": a, "to": b, "emotion": name, "strength": 1.0}
    {"op": "move", "who": ref, "part": P, "from": a, "to": b, "file": animation, "offset": 0, "speed": 1, "loop": false,
     "turn": 0, "ahead": 0, "side": 0}                          another movement of the body, where the person stands at that moment;
                                                                turned to their left (degrees), some metres ahead / to their left
    {"op": "place", "who": ref, "part": P, "from": a, "to": b, "ahead": 0, "side": 0, "up": 0, "turn": 0}     somebody stands (and walks)
                                                                somewhere else meanwhile: metres ahead / to their left / up, turned to
                                                                their left, all seen from where they stand at the beginning
    {"op": "show", "who": ref, "part": P, "from": a, "to": b, "opacity": 0, "fade": 0}     how much of somebody is to be seen (0 = nothing,
                                                                1 = all); fade: seconds it takes to get there and back
    {"op": "camera", "part": P, "from": a, "to": b, "view": view, "end": view}             a camera of one's own: one shot with this view,
                                                                which glides to another one when "end" is given.
                                                                view = {"p": place, "r": turn in degrees, "fov": degrees, "focus": metres}
    {"op": "line", "line": ref, "off": true} / {"op": "line", "line": ref, "move": +-seconds}
    {"op": "next", "part": P, "to": Q}                          which part follows when P has ended

ref = {"id": node number, "part": P, "at": seconds, ...} as describe() gives it.
"""
import math
import re
import struct

import numpy as np

import sceneio
import stagepose
from sceneio import SceneFile, SceneError
from stageio import StageError

SECOND = 3600                    # the files count in 3600ths of a second
FRAME = 60                       # everything sits on whole 60ths of a second
GAME_ID = 0x60000000             # numbers of what the gameplay half knows too: this + its place in _timelineEventList
LENSES = [("Fov_20_CloseUp", "Very close"), ("Fov_25_Medium_CloseUp", "Close"), ("Fov_30_Bust", "Head and shoulders"),
          ("Fov_35_Medium", "Waist up"), ("Fov_40_Full", "Whole body"), ("Fov_40_External", "Whole body, outdoors"),
          ("Fov_50_Wide", "Wide"), ("Fov_60_ExWide", "Very wide")]
EMOTIONS = [("normal", "Neutral"), ("calm", "Calm"), ("happy", "Happy"), ("smug", "Smug"), ("arrogant", "Arrogant"),
            ("boring", "Bored"), ("uneasy", "Uneasy"), ("Worry", "Worried"), ("Embarrassed", "Embarrassed"), ("sadness", "Sad"),
            ("Fear", "Afraid"), ("anger", "Angry"), ("Rage", "Furious"), ("Attack", "Attacking"), ("Get_Hit", "Taking a hit"),
            ("injury", "In pain"), ("CloseEye", "Eyes closed")]
# scenes of the game that use what some files do not describe (a file only describes the classes it uses)
DONORS = ("cd_seq_quest_bloodcoronation_3350_dlc", "cd_seq_quest_bloodcoronation_2500_dlc", "cd_seq_quest_greymanecamp_3300_dlc")
CUTSCENE = re.compile(r"Timeline\.set_cutScene\(\s*(?!false)\w", re.I)
BRANCH = re.compile(r"\w+\.branch\w*\(\s*([^,)]+)")
CONDITION = re.compile(r"!?\w+\.condition_(\w+)\(")
OPS = ("cut", "hold", "shot", "camera", "face", "place", "move", "show", "line", "next")
OPACITY = "GameCharacterActorOpacityEventData"
BODY = "GameBodyAnimationEventData"
NO_NEXT = 0xFFFFFFFF


class CutError(Exception):
    """This change cannot be made to this scene; the text says why, in plain words."""


def start(o): return o["_startTimePiece"] or 0
def end(o): return start(o) + (o["_timePieceLength"] or 0) + 1          # the first moment after it
def secs(n): return round(n / SECOND, 3)
def pieces(seconds): return int(round(seconds * SECOND / FRAME)) * FRAME


def _set(o, name, value):
    if (o[name] or 0) != value or (value and not o.has(name)): o[name] = value


def place(o, a, b):
    """Puts a segment at [a, b)."""
    _set(o, "_startTimePiece", a)
    _set(o, "_timePieceLength", b - a - 1)


def is_segment(o): return o.name.startswith("TimelineSegmentNode")


class Scene:
    def __init__(self, paseq, paseqc, pastage=b"", donors=None, poses=None):
        try:
            self.q, self.c = SceneFile(paseq), SceneFile(paseqc)
        except SceneError as x:
            raise CutError("This scene's files cannot be read (%s). The game may have been updated." % x)
        self.stage = pastage or b""
        self.donors = donors or (lambda name: None)         # name of a class -> a SceneFile that describes it, or None
        self.poses = poses                                  # a stagepose.Poses: where somebody is while an animation plays
        self.notes = []
        self.brought = set()                                # animations of the user that are used: their paths in the game
        self.tree = self.q.root.child("_timelineRootNode")
        if self.tree is None: raise CutError("This scene has no timeline.")
        self.parts = self._parts()
        self.cutscenes = self._cutscenes()
        self.of_part = {p["name"]: p for p in self.parts}
        self._tracks = None

    # ------------------------------------------------------------------------------------------------ what is in it

    def _parts(self):
        halves = {}
        for o in self.c.root.items("_timelineList"): halves.setdefault(o["_timelineName"], o)
        sections = {}
        for o in self.q.objects("TimelineSectionSegmentNode"): sections.setdefault(o["_sectionName"], o)
        out = []
        for o in self.q.objects("GameData_Timeline"):
            name = o["_timelineName"] or ""
            out.append({"name": name, "a": start(o), "b": (o["_endTimePiece"] or 0) + 1, "data": o, "game": halves.get(name),
                        "section": sections.get(name)})
        return out

    @staticmethod
    def tags(part): return [t for t in part["data"]["_tagList"] or ()]

    def _cutscenes(self):
        """The parts of each cutscene, as re/gen_scenes.py counts them (scenes.json, "<scene>#2")."""
        cut = [any(CUTSCENE.match(t) for t in self.tags(p)) for p in self.parts]
        at = {p["name"]: i for i, p in enumerate(self.parts)}
        one = list(range(len(self.parts)))

        def root(i):
            while one[i] != i: i = one[i]
            return i
        for i, p in enumerate(self.parts):
            for t in self.tags(p) if cut[i] else ():
                m = BRANCH.match(t)
                j = at.get(m.group(1).strip()) if m else None
                if j is not None and cut[j]: one[max(root(i), root(j))] = min(root(i), root(j))
        runs = {}
        for i, c in enumerate(cut):
            if c: runs.setdefault(root(i), []).append(self.parts[i])
        return [runs[k] for k in sorted(runs)]

    def tracks(self):
        """Every track with the tracks above it, in the file's order: [(track, [its parents, outermost first])]."""
        if self._tracks is None:
            out = []

            def walk(o, above):
                for x in o.items("_childNodeList"):
                    if x.name.startswith("TimelineSegment") or x.name.startswith("TimelineSection") or "KeyFrame" in x.name: continue
                    out.append((x, above))
                    walk(x, above + [x])
            walk(self.tree, [])
            self._tracks = out
        return self._tracks

    def event_tracks(self, kind): return [(t, up) for t, up in self.tracks() if t["_eventDataMetaName"] == kind]

    def segments(self, track, a=None, b=None):
        out = [s for s in track.items("_childNodeList") if is_segment(s)]
        if a is not None: out = [s for s in out if start(s) < b and end(s) > a]
        return sorted(out, key=start)

    def actors(self): return [t for t, _up in self.tracks() if t.name.endswith("ActorTrackNode")]

    @staticmethod
    def actor_of(up): return next((x for x in reversed(up) if x.name.endswith("ActorTrackNode")), None)

    def cameras(self):
        return {t["_controlTargetId"]: t for t, _up in self.tracks() if t.name == "SpawnableSceneObjectTrackNode" and t["_controlTargetId"]}

    def shots(self, a=0, b=1 << 31):
        """The shots of a stretch: [(segment, its track)], by time."""
        out = [(s, t) for t, _up in self.event_tracks("CameraSelectorEventData") for s in self.segments(t, a, b)]
        return sorted(out, key=lambda x: start(x[0]))

    def lines(self, a=0, b=1 << 31):
        """[(segment, track, the actor's track or None, narration?)] of what is said, by time."""
        out = []
        for kind in ("GameCharacterSubtitleEventData", "GameNarrationSubtitleEventData"):
            for t, up in self.event_tracks(kind):
                out += [(s, t, self.actor_of(up), "Narration" in kind) for s in self.segments(t, a, b)]
        return sorted(out, key=lambda x: start(x[0]))

    @staticmethod
    def said(seg):
        """The CommonDialogData of a line."""
        d = seg.child("_eventData")
        if d is None: return None
        many = d.items("_dialogDataList")
        return next((x for x in many if x["_subtitleStringKey"]), None) or d.child("_dialogData") or (many[0] if many else None)

    def lens(self, camera, a, b):
        """The lens preset a camera has during a shot: (its segment, its track) or (None, None)."""
        best = (0, None, None)
        for t, up in self.event_tracks("CameraParameterPresetEventData"):
            if camera in up:
                for s in self.segments(t, a, b):
                    n = min(end(s), b) - max(start(s), a)
                    if n > best[0]: best = (n, s, t)
        return best[1:]

    # ------------------------------------------------------------------------------------------------ as plain data

    def describe(self, nth):
        if not 1 <= nth <= len(self.cutscenes): raise CutError("This scene has no cutscene number %d any more." % nth)
        parts, out, at = self.cutscenes[nth - 1], [], 0
        cams = self.cameras()
        cam_names = {i: t["_nameForEditor"] or "camera %d" % i for i, t in cams.items()}
        for p in parts:
            a, b = p["a"], p["b"]
            ref = lambda s, **more: dict({"id": s["_nodeId"], "part": p["name"], "at": secs(max(start(s), a) - a)}, **more)
            span = lambda s: {"t": secs(max(start(s), a) - a), "d": secs(min(end(s), b) - max(start(s), a))}
            shots, lines, people = [], [], {}
            for s, _t in self.shots(a, b):
                d = s.child("_eventData")
                cam = d["_controlTargetId"] if d is not None else None
                ls = self.lens(cams[cam], max(start(s), a), min(end(s), b))[0] if cam in cams else None
                shots.append(dict(span(s), ref=ref(s), camera=cam_names.get(cam, ""), lens=ls.child("_eventData")["_cameraParameterPresetName"] if ls else ""))
            for s, _t, who, narr in self.lines(a, b):
                d = self.said(s)
                if d is None or not d["_subtitleStringKey"]: continue
                lines.append(dict(span(s), ref=ref(s, key=d["_subtitleStringKey"]), key=d["_subtitleStringKey"], who=who["_nodeId"] if who else None,
                                  breath=d.get("_isVisible", 1) == 0, narration=narr))
            for w in self.actors():
                e = {"id": w["_nodeId"], "ref": {"id": w["_nodeId"], "name": w["_nameForEditor"] or ""}, "name": w["_nameForEditor"] or "",
                     "character": (w.child("_actorTrackNodeData") or {}).get("_spawnCharacterKey") or 0,
                     "you": (w.child("_actorTrackNodeData") is not None and "CurrentControl" in w.child("_actorTrackNodeData").name),
                     "person": w.name == "CharacterActorTrackNode", "faces": [], "moves": [], "lips": []}
                for t, up in self.tracks():
                    if self.actor_of(up) is not w: continue
                    kind = t["_eventDataMetaName"]
                    if kind == "GameEmotionAnimationEventData":
                        for s in self.segments(t, a, b):
                            d = s.child("_eventData")
                            if d is not None: e["faces"].append(dict(span(s), emotion=d["_emotionAnimationName"] or "normal", strength=round(d.get("_intensity", 1.0), 3)))
                    elif kind == "GameBodyAnimationEventData":
                        for s in self.segments(t, a, b):
                            d = s.child("_eventData")
                            if d is not None: e["moves"].append(dict(span(s), name=_motion(d), file=_file(d), loop=bool(d.get("_isLoop", 1))))
                    elif kind == "GameFaceAnimationEventData":
                        e["lips"] += [span(s) for s in self.segments(t, a, b)]
                if e["faces"] or e["moves"] or e["lips"] or any(x["who"] == w["_nodeId"] for x in lines): people[w["_nodeId"]] = e
            sounds = [dict(span(s), name=_sound(s)) for t, _up in self.event_tracks("TimelineObjectSoundEventData") for s in self.segments(t, a, b)]
            out.append({"name": p["name"], "at": secs(at), "length": secs(b - a), "shots": shots, "lines": lines, "people": list(people.values()),
                        "sounds": sorted((x for x in sounds if x["name"]), key=lambda x: x["t"]),
                        "cuts": [[round(x / 60, 3), round(y / 60, 3)] for x, y in self._skips(p)],
                        "next": self.follows(p), "battle": any(re.match(r"Timeline\.set_cutScene\(\s*battle", t, re.I) for t in self.tags(p))})
            at += b - a
        return {"nth": nth, "total": len(self.cutscenes), "length": secs(at), "parts": out, "scene_parts": [p["name"] for p in self.parts], "chain": self.chain()}

    def chain(self):
        """Every part of the scene in the file's order, as somebody can tell them apart: {"name", "cutscene": which one it belongs to (0: a
        stretch you play), "length", "until": what the game waits for before it goes on from there (its own word, "enterTrigger"; "" when
        that is only time), "first": the key of the first words in it}."""
        of = {p["name"]: n for n, c in enumerate(self.cutscenes, 1) for p in c}
        out = []
        for p in self.parts:
            until, last = "", ""
            for t in self.tags(p):               # (a condition, then where it leads to)
                m = CONDITION.match(t)
                if m: last = m.group(1)
                elif BRANCH.match(t): until = last; break
            first = next((d["_subtitleStringKey"] for d, s in ((self.said(s), s) for s, _t, _w, _n in self.lines(p["a"], p["b"]))
                          if d is not None and d["_subtitleStringKey"] and d.get("_isVisible", 1) != 0), "")
            out.append({"name": p["name"], "cutscene": of.get(p["name"], 0), "length": secs(p["b"] - p["a"]),
                        "until": "" if until in ("timelineEnd", "frame") else until, "first": first})
        return out

    @staticmethod
    def _skips(p):
        return [(o["_skipStartFrame"] or 0, o["_skipEndFrame"] or 0) for o in p["section"].items("_skipFrameDatas")] if p["section"] else []

    # ------------------------------------------------------------------------------------------------ finding things again

    def part(self, name):
        p = self.of_part.get(name)
        if p is None: raise CutError("The game's scene no longer has the part “%s”." % name)
        return p

    def moment(self, p, seconds, what="That moment"):
        """A time in a part as the file's time, held inside the part."""
        n = pieces(float(seconds))
        if n < 0 or n > p["b"] - p["a"] + SECOND: raise CutError("%s (%.1f s) is outside the part “%s”, which is %.1f s long." % (what, seconds, p["name"], secs(p["b"] - p["a"])))
        return p["a"] + min(n, p["b"] - p["a"])

    def _find(self, ref, all_, same, what, near=1.5):
        """The segment a ref means: by its number, or (after an update) the nearest of the same kind within `near` seconds."""
        p = self.part(ref.get("part"))
        want = p["a"] + pieces(float(ref.get("at") or 0))
        here = [x for x in all_ if start(x[0]) < p["b"] and end(x[0]) > p["a"]]
        hit = [x for x in here if x[0]["_nodeId"] == ref.get("id") and same(x) and abs(max(start(x[0]), p["a"]) - want) <= near * SECOND]
        if not hit:
            hit = sorted((x for x in here if same(x) and abs(max(start(x[0]), p["a"]) - want) <= near * SECOND), key=lambda x: abs(start(x[0]) - want))
        if not hit: raise CutError("%s is not in the game's cutscene any more." % what)
        return hit[0]

    def find_shot(self, ref): return self._find(ref, self.shots(), lambda x: True, "The shot at %.1f s" % float(ref.get("at") or 0))

    def find_line(self, ref):
        key = (ref.get("key") or "").lower()
        return self._find(ref, self.lines(), lambda x: ((self.said(x[0]) or {}).get("_subtitleStringKey") or "").lower() == key,
                          "The line at %.1f s" % float(ref.get("at") or 0), 1e6)

    def find_actor(self, ref):
        a = self.actors()
        hit = [x for x in a if x["_nodeId"] == ref.get("id") and (x["_nameForEditor"] or "") == (ref.get("name") or "")] or \
              [x for x in a if (x["_nameForEditor"] or "") == (ref.get("name") or "")]
        if not hit: raise CutError("“%s” is not in the game's cutscene any more." % ref.get("name"))
        return hit[0]

    # ------------------------------------------------------------------------------------------------ building blocks

    def new_id(self):
        """The timeline's next free number."""
        i = self.tree["_lastNodeId"] or 0
        self.tree["_lastNodeId"] = i + 1
        return i

    def know(self, *names):
        for n in names:
            if self.q.class_id(n) is None:
                d = self.donors(n)
                if d is None: raise CutError("This scene has nothing of that kind, and no example of it was found in the game's files.")
                self.q.borrow(d, n)

    def copy(self, seg):
        """A copy of a segment (or key list) with numbers of its own."""
        c = self.q.copy(seg)
        stack = [c]
        while stack:
            o = stack.pop()
            if (o["_nodeId"] or 0) and o["_nodeId"] < 0x20000000: o["_nodeId"] = self.new_id()
            stack.extend(x for x in o.items("_childNodeList"))
        return c

    def put(self, track, segs):
        """The track's segments are now these (whatever else hangs on it stays in front)."""
        rest = [x for x in track.items("_childNodeList") if not is_segment(x)]
        track.set_items("_childNodeList", rest + sorted(segs, key=start))

    @staticmethod
    def keys(seg): return [(kl, kl.items("_childNodeList")) for kl in seg.items("_childNodeList") if "KeyFrameList" in kl.name]

    def _value_at(self, ks, t):
        """A key for the moment t: what the curve is there. ks = the keys of one channel, not empty."""
        k = self.q.copy(ks[0])
        if (k["_nodeId"] or 0): k["_nodeId"] = self.new_id()
        before = [x for x in ks if start(x) <= t]
        after = [x for x in ks if start(x) > t]
        _set(k, "_startTimePiece", t)
        near = before[-1] if before else after[0]
        if near is not ks[0]:
            for f in ("_value", "_innerTangent", "_outerTangent", "_interpolationMode"):
                if k.field(f) is None: continue
                if near.has(f): k[f] = near[f]
                else: k.drop(f)
        if not before or not after and t > start(before[-1]):      # outside its keys a curve stays where it is
            for f in ("_innerTangent", "_outerTangent"):
                if k.field(f) is not None and k.has(f): k.drop(f)
        if not before or not after or "Float" not in k.name: return k
        a, b = before[-1], after[0]
        n = start(b) - start(a)
        x, dt = (t - start(a)) / n, n / SECOND
        v0, v1, mode = a["_value"] or 0.0, b["_value"] or 0.0, a.get("_interpolationMode")
        if mode in (0, 1):                                         # it stays, or goes straight to the next
            if mode: k["_value"] = v0 + (v1 - v0) * x
            return k
        m0, m1 = 3 * (a["_outerTangent"] or 0.0) * dt, -3 * (b["_innerTangent"] or 0.0) * dt         # kept as value per third of a second
        if x > 0:
            k["_value"] = (2 * x**3 - 3 * x**2 + 1) * v0 + (x**3 - 2 * x**2 + x) * m0 + (3 * x**2 - 2 * x**3) * v1 + (x**3 - x**2) * m1
            slope = ((6 * x**2 - 6 * x) * v0 + (3 * x**2 - 4 * x + 1) * m0 + (6 * x - 6 * x**2) * v1 + (3 * x**2 - 2 * x) * m1) / dt
            k["_innerTangent"], k["_outerTangent"] = -slope / 3, slope / 3
        return k

    def trim(self, seg, a, b, by=0):
        """Leaves of a segment only what lies in [a, b), and moves it by `by`."""
        s, e = start(seg), end(seg)
        a, b = max(a, s), min(b, e)
        for kl, ks in self.keys(seg):
            if not ks: continue
            inside = [k for k in ks if a <= start(k) and (start(k) < b or b == e)]         # (a last key can sit right on the end)
            if not inside or start(inside[0]) > a and start(ks[0]) < a: inside.insert(0, self._value_at(ks, a))
            last = b - FRAME                                   # it still glides to where it was at the end
            if inside and b < e and start(ks[-1]) >= b and start(inside[-1]) < last and "Float" in ks[0].name: inside.append(self._value_at(ks, last))
            for k in inside if by else (): _set(k, "_startTimePiece", start(k) + by)
            kl.set_items("_childNodeList", inside)
        d = seg.child("_eventData")
        if a > s:
            if d is not None and d.field("_playSpeed") is not None and d.field("_startOffset") is not None and not d.get("_isLoop", 1):
                d["_startOffset"] = (d["_startOffset"] or 0.0) + (a - s) / SECOND * d.get("_playSpeed", 1.0)
            if seg.has("_fadeInLength"): seg.drop("_fadeInLength")
            if d is not None and d.has("_startBlendingTime"): d["_startBlendingTime"] = 0.0
        if b < e and seg.has("_fadeOutLength"): seg.drop("_fadeOutLength")
        place(seg, a + by, b + by)
        return seg

    def clear(self, track, a, b):
        """Takes [a, b) out of a track; what reaches over it is kept on both sides."""
        out = []
        for s in self.segments(track):
            if end(s) <= a or start(s) >= b: out.append(s); continue
            right = self.trim(self.copy(s), b, end(s)) if end(s) > b else None
            if start(s) < a: out.append(self.trim(s, start(s), a))
            if right is not None: out.append(right)
        self.put(track, out)

    def new_track(self, owner, kind):
        """A new empty event track of an actor."""
        self.know("TimelineEventDataTrackNode")
        return self._hang(owner, self.q.make("TimelineEventDataTrackNode", _nodeId=self.new_id(), _eventDataMetaName=kind))

    # ------------------------------------------------------------------------------------------------ the changes

    def apply(self, changes):
        """Makes the changes. Their times are those of the original, so what moves everything after it comes last."""
        by = {op: [c for c in changes if c.get("op") == op] for op in OPS}
        if sum(map(len, by.values())) != len(changes): raise CutError("There is a change of a kind this version does not know.")
        try:
            found = [(c, self.find_line(c["line"])) for c in by["line"]]
            self._shots(by["shot"])
            for c in by["camera"]: self._camera(c)
            for c in by["face"]: self._face(c)
            for c in by["place"]: self._move_place(c)              # (a movement begins where the person then stands)
            for c in sorted(by["move"], key=lambda c: (c.get("part") or "", float(c.get("from") or 0))): self._move(c)
            for c in by["show"]: self._see(c)
            for c, hit in found: self._line(c, hit)
            for c in by["next"]: self._next(c)
            cuts, holds = self._cuts(by["cut"]), []
            for c in by["hold"]:
                p = self.part(c.get("part"))
                at, n = self.moment(p, c.get("at", 0)), pieces(float(c.get("seconds") or 0))
                if n <= 0: raise CutError("The time to add has to be more than nothing.")
                if at <= p["a"]: at = p["a"] + FRAME
                if at >= p["b"]: at = p["b"] - FRAME
                if any(a < at < b for a, b in cuts): self.notes.append("The time added at %.1f s of “%s” lies inside a stretch you cut out, so it is not seen." % (c.get("at", 0), p["name"]))
                holds.append((at, n))
            for at, n in sorted(holds, reverse=True): self._hold(at, n)
        except SceneError as x:
            raise CutError("The change does not fit this scene's files (%s)." % x)
        except (KeyError, TypeError, ValueError, struct.error) as x:
            raise CutError("A change is not complete (%s: %s)." % (type(x).__name__, x))
        return self

    def _shots(self, changes):
        todo = [(c, self.find_shot(c["shot"])) for c in changes]
        pictures = []
        for c, (s, _t) in todo:
            if c.get("picture"):
                src, _ = self.find_shot(c["picture"])
                pictures.append((s, self._picture(src)))
        # when it begins: the shot before it ends there
        for c, (s, t) in todo:
            if c.get("start") is None: continue
            p = self.part(c["shot"]["part"])
            at = self.moment(p, c["start"], "The new start of the shot")
            row = self.segments(t)
            i = row.index(s)
            before = row[i - 1] if i and end(row[i - 1]) >= start(s) - FRAME else None
            low = start(before) + FRAME if before is not None else p["a"]
            if before is not None and start(before) < p["a"]: low = p["a"]
            if not low <= at <= end(s) - FRAME:
                raise CutError("The shot at %.1f s can only begin between %.1f s and %.1f s." % (c["shot"]["at"], secs(low - p["a"]), secs(end(s) - FRAME - p["a"])))
            if before is not None: place(before, start(before), at)
            place(s, at, end(s))
        for s, picture in pictures: self._show(s, picture)
        for c, (s, _t) in todo:
            if c.get("lens"): self._lens(s, c["lens"])

    def _picture(self, seg):
        """What a shot shows: its camera and copies of all that camera's curves and settings during the shot."""
        d = seg.child("_eventData")
        cam = self.cameras().get(d["_controlTargetId"]) if d is not None else None
        if cam is None: raise CutError("That shot has no camera of its own, so its picture cannot be used elsewhere.")
        a, b, tracks = start(seg), end(seg), []
        for t, up in self.tracks():
            if cam not in up: continue
            segs = self.segments(t, a, b)
            if segs or self.segments(t): tracks.append((t, [self.trim(self.copy(s), a, b) for s in segs]))
        return {"a": a, "b": b, "camera": cam, "event": self.q.copy(d), "tracks": tracks}

    def _show(self, seg, pic):
        a, b = start(seg), end(seg)
        i = seg.field("_eventData")
        seg.vals[i] = self.q.copy(pic["event"])
        n = min(b - a, pic["b"] - pic["a"])
        for t, segs in pic["tracks"]:
            self.clear(t, a, b)
            new = []
            for s in segs:
                if start(s) >= pic["a"] + n: continue
                last = end(s) >= pic["a"] + n
                s = self.trim(s, pic["a"], pic["a"] + n, a - pic["a"])
                if last and b - a > n: place(s, start(s), b)            # a longer shot keeps the last picture
                new.append(s)
            self.put(t, self.segments(t) + new)

    def _lens(self, seg, name):
        if name not in dict(LENSES): raise CutError("There is no lens “%s”." % name)
        d = seg.child("_eventData")
        cam = self.cameras().get(d["_controlTargetId"]) if d is not None else None
        a, b = start(seg), end(seg)
        s, t = self.lens(cam, a, b) if cam is not None else (None, None)
        if s is None: raise CutError("The camera of the shot at %.1f s has no lens setting to change." % secs(a - self._part_at(a)["a"]))
        new = self.copy(s)
        for f in ("_fadeInLength", "_fadeOutLength"): new.drop(f)
        self.clear(t, a, b)
        place(new, a, b)
        new.child("_eventData")["_cameraParameterPresetName"] = name
        self.put(t, self.segments(t) + [new])

    def _part_at(self, t): return next((p for p in self.parts if p["a"] <= t < p["b"]), self.parts[-1])

    def _face(self, c):
        who, p = self.find_actor(c["who"]), self.part(c["part"])
        a, b = self.moment(p, c["from"]), self.moment(p, c["to"])
        if b - a < FRAME: raise CutError("A face needs a stretch of time.")
        if c.get("emotion") not in dict(EMOTIONS): raise CutError("There is no face “%s”." % c.get("emotion"))
        kind = "GameEmotionAnimationEventData"
        self.know("TimelineSegmentNode_EventData", kind)
        t = next((t for t, up in self.event_tracks(kind) if self.actor_of(up) is who), None) or self.new_track(who, kind)
        self.clear(t, a, b)
        d = self.q.make(kind, _emotionAnimationName=c["emotion"], _intensity=max(0.0, min(1.5, float(c.get("strength", 1.0)))), _fadeInTime=0.3, _fadeOutTime=0.0)
        s = self.q.make("TimelineSegmentNode_EventData", _nodeId=self.new_id(), _startTimePiece=a, _timePieceLength=b - a - 1, _fadeInLength=1080)
        s["_eventData"] = d
        self.put(t, self.segments(t) + [s])

    def _line(self, c, hit):
        s, t, who, _narr = hit
        # the lips that go with it: the actor's face clips that start while it is said, up to the actor's next line
        a = start(s)
        nxt = min((start(x[0]) for x in self.lines() if x[2] is who and start(x[0]) > a), default=end(s))
        lips = [(x, lt) for lt, up in self.event_tracks("GameFaceAnimationEventData") if who is not None and self.actor_of(up) is who
                for x in self.segments(lt) if a - 12 * FRAME <= start(x) < min(nxt - 12 * FRAME, end(s)) or start(x) == a]
        if c.get("off"):
            self.put(t, [x for x in self.segments(t) if x is not s])
            for x, lt in lips: self.put(lt, [y for y in self.segments(lt) if y is not x])
            return
        by = pieces(float(c.get("move") or 0))
        if not by: return
        p = self._part_at(a)
        if not p["a"] <= a + by < p["b"] - FRAME: raise CutError("The line at %.1f s cannot be moved out of its part." % secs(a - p["a"]))
        for x, lt in [(s, t)] + lips:
            row = [y for y in self.segments(lt) if y is not x and (y["_rowIndex"] or 0) == (x["_rowIndex"] or 0)]
            prev = max((y for y in row if start(y) < start(x)), key=start, default=None)
            after = min((start(y) for y in row if start(y) >= start(x)), default=p["b"])
            to = max(p["a"], start(x) + by)
            if after <= to + FRAME or prev is not None and start(prev) >= to - FRAME:
                raise CutError("The line at %.1f s cannot be moved past another line of the same person." % secs(a - p["a"]))
            if prev is not None and end(prev) > to: place(prev, start(prev), to)
            until = max(min(end(x) + by, after, p["b"]), to + FRAME)
            for kl, ks in self.keys(x):
                for k in ks: _set(k, "_startTimePiece", start(k) + by)
            place(x, to, until)
            self.put(lt, self.segments(lt))

    # ---- curves of one's own

    def _curve(self, a, b, channels):
        """A new piece of a curve for [a, b): channels = [[(moment, value), ...] for each number]; from one key to the next it glides."""
        self.know("TimelineSegmentNode", "TimelineKeyFrameListNode", "TimelineFloatKeyFrameNode")
        x = self.q.make("TimelineSegmentNode", _nodeId=self.new_id(), _startTimePiece=a, _timePieceLength=b - a - 1)
        x.set_items("_childNodeList", [self._list(i, ks) for i, ks in enumerate(channels)])
        return x

    def _list(self, channel, ks, name="TimelineKeyFrameListNode", **more):
        out = self.q.make(name, _nodeId=self.new_id(), **more)
        if channel: out["_channelIndex"] = channel
        row = []
        for t, v in ks:
            k = self.q.make("TimelineFloatKeyFrameNode", _nodeId=self.new_id(), _startTimePiece=t)
            if v: k["_value"] = float(v)
            row.append(k)
        out.set_items("_childNodeList", row)
        return out

    def _hang(self, owner, node):
        """One more track under another."""
        kids, order = owner.items("_childNodeList") + [node], owner["_updateOrderList"] if owner.field("_updateOrderList") is not None else None
        owner.set_items("_childNodeList", kids)
        if order is not None and len(order) == len(kids) - 1: owner["_updateOrderList"] = list(order) + [len(kids) - 1]
        self._tracks = None
        return node

    def _prop(self, owner, name, channels):
        """The track of one property right under `owner`; made when there is none."""
        for t in owner.items("_childNodeList"):
            if t["_propertyName"] == name: return t
        self.know("TimelinePropertyTrackNode")
        t = self.q.make("TimelinePropertyTrackNode", _nodeId=self.new_id(), _propertyName=name)
        for f, v in (("_variableType", 1), ("_variableChannelCount", channels), ("_propertyType", "float3" if channels > 1 else "float"), ("_isTransformElement", 1 if channels > 1 else None)):
            if v is not None and t.field(f) is not None: t[f] = v
        return self._hang(owner, t)

    def _spot(self, owner):
        """The place track of a person or a camera; made when there is none."""
        t = next((t for t, up in self.tracks() if t.name == "SequencerTransformTrackNode" and up and up[-1] is owner), None)
        if t is None:
            self.know("SequencerTransformTrackNode")
            t = self.q.make("SequencerTransformTrackNode", _nodeId=self.new_id())
            for f, v in (("_propertyType", "Transform"), ("_propertyName", "_worldTransform")):
                if t.field(f) is not None: t[f] = v
            self._hang(owner, t)
        return t

    def _whole(self): return (self.q.root["_endTimePiece"] or 0) + 1

    def _lay(self, track, a, b, new, usual=None):
        """Puts new pieces of a curve at [a, b); what was there before and after it counts again outside. usual: the values where the
        track says nothing at all."""
        old = self.segments(track)
        covered = any(start(x) <= b < end(x) for x in old)
        nxt = next((start(x) for x in old if start(x) >= b), None)
        last = next((x for x in reversed(old) if start(x) < b), None) or next(iter(old), None)
        until = nxt or min(self._whole(), max(self._part_at(max(a, b - 1))["b"], b + SECOND))
        front = rest = None
        if not covered and nxt != b and b < self._whole():
            if last is not None: rest = self._one_place(last, None, b, until) if start(last) < b else self._first(last, b, until)
            elif usual: rest = self._curve(b, until, [[(b, v)] for v in usual])
        if a > 0 and not any(start(x) < a for x in old):                # nothing before it: what counted then was the first value to come
            if old: front = self._first(old[0], 0, a)
            elif usual: front = self._curve(0, a, [[(0, v)] for v in usual])
        self.clear(track, a, b)
        self.put(track, self.segments(track) + [x for x in [front] + list(new) + [rest] if x is not None])

    def _first(self, seg, a, b):
        """A piece with one value for each number: what `seg` begins with."""
        vals = {kl.get("_channelIndex") or 0: float(ks[0]["_value"] or 0.0) for kl, ks in self.keys(seg) if ks}
        return self._curve(a, b, [[(a, vals.get(i, 0.0))] for i in range(max(vals, default=0) + 1)])

    # ---- somewhere else

    def _move_place(self, c):
        who, p = self.find_actor(c["who"]), self.part(c["part"])
        a, b = self.moment(p, c["from"]), self.moment(p, c["to"])
        if b - a < FRAME: raise CutError("Another place needs a stretch of time.")
        for t, up in self.event_tracks("GameAttachEventData"):
            if up and up[-1] is who and self.segments(t, a, b): raise CutError("“%s” is held by something at that time and goes where it goes." % c["who"].get("name"))
        try: here = self._stands(who, a)
        except StageError: here = self._place_at(who, a)
        here = stagepose.yaw(here)
        step = stagepose.placed((float(c.get("side") or 0), float(c.get("up") or 0), -float(c.get("ahead") or 0)), (0, float(c.get("turn") or 0), 0))
        d = np.linalg.inv(here) @ step @ here                       # the same for every place meanwhile, so whoever walks goes on walking
        turn = stagepose.back(d)[1][1]
        i, spot = who["_initTransform"], self._spot(who)
        at, way = self._prop(spot, "_position", 3), self._prop(spot, "_rotation", 3)
        for t, usual in ((at, [float(x) for x in i[7:10]] if i and len(i) == 10 else [0.0] * 3), (way, stagepose.back(stagepose.matrix((0, 0, 0), i[3:7]))[1] if i and len(i) == 10 else [0.0] * 3)):
            segs, new = self.segments(t), []
            marks = sorted({a} | {x for s in segs for x in (start(s), end(s)) if a < x < b})
            for u, v in zip(marks, marks[1:] + [b]):
                s = next((x for x in reversed(segs) if start(x) <= u), None)
                if s is None: x = self._first(segs[0], u, v) if segs else self._curve(u, v, [[(u, w)] for w in usual])
                elif end(s) > u: x = self.trim(self.copy(s), u, v)
                else: x = self._one_place(s, None, u, v)
                ch = {kl.get("_channelIndex") or 0: kl for kl, ks in self.keys(x) if ks}
                for n in range(3):
                    if n not in ch: ch[n] = self._list(n, [(u, 0.0)]); x.set_items("_childNodeList", x.items("_childNodeList") + [ch[n]])
                if t is way:
                    for k in ch[1].items("_childNodeList"): k["_value"] = float(k["_value"] or 0.0) + turn
                else: self._turned(ch, d)
                new.append(x)
            self._lay(t, a, b, new, usual)

    def _turned(self, ch, d):
        """Moves a curve of places by d (a turn about the upright and a step). Its x and z then depend on both, so both get keys at
        the same moments; between them the curve stays exactly what it was."""
        for k in ch[1].items("_childNodeList"): k["_value"] = float(k["_value"] or 0.0) + float(d[3, 1])
        X, Z = ch[0].items("_childNodeList"), ch[2].items("_childNodeList")
        times = sorted({start(k) for k in X} | {start(k) for k in Z})
        if len(X) == len(Z) == 1: times = times[:1]
        rows = [(self._value_at(X, t), self._value_at(Z, t)) for t in times]
        for ks, i in ((X, 0), (Z, 1)):                                # outside its own keys a curve stays where it is
            for t, r in zip(times, rows):
                if t == start(ks[0]) and r[i].has("_innerTangent"): r[i].drop("_innerTangent")
                if t == start(ks[-1]) and r[i].has("_outerTangent"): r[i].drop("_outerTangent")
        for kx, kz in rows:
            for f in ("_value", "_innerTangent", "_outerTangent"):
                x, z = float(kx[f] or 0.0), float(kz[f] or 0.0)
                e = (float(d[3, 0]), float(d[3, 2])) if f == "_value" else (0.0, 0.0)
                nx, nz = x * d[0, 0] + z * d[2, 0] + e[0], x * d[0, 2] + z * d[2, 2] + e[1]
                for k, v in ((kx, nx), (kz, nz)):
                    if v or k.has(f): k[f] = float(v)
        ch[0].set_items("_childNodeList", [r[0] for r in rows]); ch[2].set_items("_childNodeList", [r[1] for r in rows])

    # ---- to be seen or not

    def _opacity(self, who, segs, t):
        """How much of somebody is to be seen at a moment, by the curve inside the game's events."""
        s = next((x for x in reversed(segs) if start(x) <= t), None)
        if s is None:                                                # nothing said yet: there, unless they only come with the first event
            if not segs or any(start(x) < start(segs[0]) for k in (BODY, "GameFaceAnimationEventData") for tr, up in self.event_tracks(k) if self.actor_of(up) is who for x in self.segments(tr)): return 1.0
            s, t = segs[0], start(segs[0])
        ks = next((ks for kl, ks in self.keys(s) if kl["_propertyName"] == "_opacity" and ks), None)
        if ks: return float(self._value_at(ks, min(t, end(s) - 1))["_value"] or 0.0)
        d = s.child("_eventData")
        return float(d.get("_opacity", 1.0)) if d is not None else 1.0

    def _opaque(self, a, b, ks):
        x = self.q.make("TimelineSegmentNode_EventData", _nodeId=self.new_id(), _startTimePiece=a, _timePieceLength=b - a - 1)
        x["_eventData"] = self.q.make(OPACITY, **({"_opacity": float(ks[0][1])} if ks[0][1] != 1 else {}))
        x.set_items("_childNodeList", [self._list(0, ks, "TimelineNewKeyFrameListNode", _variableType=1, _propertyName="_opacity", _propertyDataType="float")])
        return x

    def _see(self, c):
        who, p = self.find_actor(c["who"]), self.part(c["part"])
        a, b = self.moment(p, c["from"]), self.moment(p, c["to"])
        if b - a < FRAME: raise CutError("To show or hide somebody needs a stretch of time.")
        much, fade = max(0.0, min(1.0, float(c.get("opacity") or 0))), min(pieces(float(c.get("fade") or 0)), (b - a) // 2 // FRAME * FRAME)
        self.know("TimelineSegmentNode_EventData", OPACITY, "TimelineNewKeyFrameListNode", "TimelineFloatKeyFrameNode")
        t = next((t for t, up in self.event_tracks(OPACITY) if up and up[-1] is who), None) or self.new_track(who, OPACITY)
        segs = self.segments(t)
        before, after = self._opacity(who, segs, max(p["a"], a - 1)), self._opacity(who, segs, b)
        ks = [(a, before), (a + fade, much)] if fade and before != much else [(a, much)]
        if fade and after != much:
            if ks[-1][0] < b - fade: ks.append((b - fade, much))
            ks.append((b - FRAME, after))
        nxt = next((start(x) for x in segs if start(x) >= b), None)
        rest = None
        if nxt != b and b < self._whole() and not any(start(x) <= b < end(x) for x in segs):      # afterwards as it was
            rest = self._opaque(b, nxt or min(self._whole(), max(p["b"], b + SECOND)), [(b, after)])
        front = self._opaque(0, a, [(0, before)]) if a > 0 and not any(start(x) < a for x in segs) else None
        self.clear(t, a, b)
        self.put(t, self.segments(t) + [x for x in (front, self._opaque(a, b, ks), rest) if x is not None])

    # ---- a camera of one's own

    def _camera(self, c):
        p = self.part(c["part"])
        a, b = self.moment(p, c["from"]), self.moment(p, c["to"])
        if b - a < 6 * FRAME: raise CutError("A camera needs at least 0.1 seconds.")
        v = c["view"]; w = c.get("end") or v
        for x in (v, w):
            if len(x["p"]) != 3 or len(x["r"]) != 3 or not 1 <= float(x["fov"]) <= 170: raise CutError("The view of the camera is not complete.")
        row, cams = self.shots(a, b), self.cameras()
        inside = {id(up[-2]): t for t, up in self.tracks() if t["_propertyName"] == "_camera" and len(up) > 1}      # what is set inside a camera
        cam = lambda x: cams.get(x.child("_eventData")["_controlTargetId"]) if x.child("_eventData") is not None else None
        fits = lambda l: [x for x in l if cam(x[0]) is not None and id(cam(x[0])) in inside]
        # the camera of that shot; where the game shows the player's own camera: the nearest one that is there
        mine, track = next(iter(fits(row) or sorted(fits(self.shots()), key=lambda x: abs(start(x[0]) - a))), (None, None))
        if mine is None: raise CutError("This scene has no camera of its own that could be used.")
        who = cam(mine)
        # one shot of its own, cut out of what is there
        new = self.copy(mine)
        for f in ("_fadeInLength", "_fadeOutLength"):
            if new.has(f): new.drop(f)
        for t in {id(t): t for _x, t in row}.values(): self.clear(t, a, b)
        place(new, a, b)
        self.put(track, self.segments(track) + [new])
        for t, up in self.event_tracks("GameAttachEventData"):         # it no longer goes along with anything
            if up and up[-1] is who: self.clear(t, a, b)
        last = b - FRAME
        two = lambda x, y: [(a, float(x))] + ([(last, float(y))] if abs(y - x) > 1e-4 else [])
        near = [y + round((x - y) / 360) * 360 for x, y in zip(v["r"], w["r"])]                  # the short way round
        spot = self._spot(who)
        for name, x, y in (("_position", v["p"], w["p"]), ("_rotation", v["r"], near)):
            self._lay(self._prop(spot, name, 3), a, b, [self._curve(a, b, [two(i, j) for i, j in zip(x, y)])])
        inner = inside[id(who)]
        # where the zoom has no curve, the lens setting of that time counts: said once more until that setting ends
        lens, wide = self.lens(who, a, b)[0], self._prop(inner, "_fovDegree", 1)
        m = re.search(r"fov_?(\d+)", lens.child("_eventData")["_cameraParameterPresetName"] or "", re.I) if lens is not None and end(lens) > b else None
        old = self.segments(wide)
        rest = [self._curve(b, min([end(lens)] + [start(x) for x in old if start(x) > b]), [[(b, float(m.group(1)))]])] if m and not any(start(x) <= b < end(x) for x in old) else []
        self.clear(wide, a, b)
        self.put(wide, self.segments(wide) + [self._curve(a, b, [two(v["fov"], w["fov"])])] + rest)
        if v.get("focus") and w.get("focus"): self._lay(self._prop(inner, "_focusDistance", 1), a, b, [self._curve(a, b, [two(v["focus"], w["focus"])])])

    # ---- another movement

    def _body(self, who):
        """What is needed to say where somebody is: (number of the character, size)."""
        d, i = who.child("_actorTrackNodeData"), who["_initTransform"]
        key = (d["_spawnCharacterKey"] if d is not None else 0) or 0
        if self.poses is None or key not in self.poses.files.looks(): raise StageError("This body is not known.")
        return key, (float(i[0]) if i and len(i) == 10 and i[0] else 1.0) * (float(who["_boneScaleForMoveControlBone"] or 0) or self.poses.files.person(key)["tall"])

    def _place_props(self, who):
        t = next((t for t, up in self.tracks() if t.name == "SequencerTransformTrackNode" and up and up[-1] is who), None)
        return {p["_propertyName"]: p for p in t.items("_childNodeList")} if t is not None else {}

    def _place_at(self, who, t):
        """Where the scene puts somebody at a moment. The place track is cut into pieces: inside one it is a curve (nearly always a
        single value), after its end the last value stays until the next piece."""
        i, out = who["_initTransform"], []
        props = self._place_props(who)
        for name in ("_position", "_rotation"):
            v = [0.0] * 3
            if name == "_position" and i and len(i) == 10: v = [float(x) for x in i[7:10]]
            segs = sorted((s for s in props[name].items("_childNodeList") if is_segment(s)), key=start) if name in props else []
            s = next((x for x in reversed(segs) if start(x) <= t), segs[0] if segs else None)
            for kl, ks in self.keys(s) if s is not None else ():
                c = kl.get("_channelIndex") or 0
                if ks and c < 3: v[c] = float(self._value_at(ks, min(t, end(s) - 1))["_value"] or 0.0)
            out.append(v)
        return stagepose.placed(*out)

    def _set_place(self, who, a, b, m, like=None):
        """The scene puts somebody at `m` from a until b; before and after it is as it was. like: {name: a piece of the track that
        moves while it lasts}, which then begins at `m`."""
        props, (p, r) = self._place_props(who), stagepose.back(m)
        for name, v in (("_position", p), ("_rotation", r)):
            t = props.get(name)
            segs = self.segments(t) if t is not None else []
            if not segs: raise CutError("The scene has no place of its own for this person, so another movement cannot be put in.")
            old = next((x for x in reversed(segs) if start(x) < b), segs[0])
            nxt = next((start(x) for x in segs if start(x) >= b), None)
            model, rest = self.copy(old), None
            if end(old) <= b and nxt != b:                         # nothing says where they are after it: what counted until now
                rest = self._one_place(old, None, b, nxt or b + SECOND)
            self.clear(t, a, b)
            x = (like or {}).get(name)
            if x is None: x = self._one_place(model, v, a, b)
            else:
                for kl, ks in self.keys(x):
                    c = kl.get("_channelIndex") or 0
                    if not ks or c > 2: continue
                    by = v[c] - float(ks[0]["_value"] or 0.0)
                    if name == "_rotation": by = (by + 180) % 360 - 180
                    for k in ks: k["_value"] = float(k["_value"] or 0.0) + by
                place(x, a, b)
            self.put(t, self.segments(t) + [x] + ([rest] if rest is not None else []))

    def _one_place(self, seg, v, a, b):
        """A piece of a place track with one value per axis: `v`, or what `seg` ends with."""
        x = self.copy(seg)
        for kl, ks in self.keys(x):
            if not ks: continue
            k, c = ks[-1], kl.get("_channelIndex") or 0
            if v is not None and c < 3: k["_value"] = float(v[c])
            for f in ("_innerTangent", "_outerTangent"):
                if k.has(f): k.drop(f)
            _set(k, "_startTimePiece", a)
            kl.set_items("_childNodeList", [k])
        for f in ("_fadeInLength", "_fadeOutLength"):
            if x.has(f): x.drop(f)
        place(x, a, b)
        return x

    def _gone(self, who, seg, inside):
        """The ground somebody has covered `inside` seconds after the start of this clip, seen from where the scene puts them."""
        d, (key, size) = seg.child("_eventData"), self._body(who)
        path, first = _file(d), d["_startOffset"] or 0.0
        m = self.poses.travel(path, first + inside * d.get("_playSpeed", 1.0), key, bool(d.get("_isLoop", 1)))
        if d.get("_useRelativeMoveControlBoneTransform", 0): m = m @ np.linalg.inv(self.poses.travel(path, first, key))
        m = m.copy(); m[3, :3] *= size
        return m

    def _ground(self, who, seg, inside):
        """Where the ground under somebody is, `inside` seconds after the start of this clip (as the game has it)."""
        return self._gone(who, seg, inside) @ self._place_at(who, start(seg) + int(inside * SECOND))

    def _go_on(self, who, seg, a, b, to):
        """The places somebody needs when the stretch a to b of a clip begins with a clip of its own at `to`: [(who, from, until,
        place, the pieces of the place track that count there)]."""
        props, out = self._place_props(who), []
        steps = sorted({a} | {start(x) for p in props.values() for x in p.items("_childNodeList") if a < start(x) < b})
        gone = self._gone(who, seg, (a - start(seg)) / SECOND)
        for u, v in zip(steps, steps[1:] + [b]):
            like = {}
            for name, p in props.items():
                x = next((x for x in reversed(self.segments(p)) if start(x) <= u), None)
                if x is not None and end(x) > u and any(len(ks) > 1 for _kl, ks in self.keys(x)): like[name] = self.trim(self.copy(x), u, min(v, end(x)), to - a)
            out.append((who, u - a + to, v - a + to, gone @ self._place_at(who, u), like))
        return out

    def _travels(self, who, seg):
        key, _size = self._body(who)                               # (StageError when nothing is known about bodies)
        return self.poses.travels(_file(seg.child("_eventData")), key)

    def _stands(self, who, t):
        """The ground under somebody at a moment."""
        segs = [s for tr, up in self.event_tracks(BODY) if self.actor_of(up) is who for s in self.segments(tr) if start(s) <= t]
        if not segs: return self._place_at(who, t)
        s = max(segs, key=start)
        return self._gone(who, s, (min(t, end(s)) - start(s)) / SECOND) @ self._place_at(who, t)

    def _body_id(self, more=0): return GAME_ID + len(self.c.root.items("_timelineEventList")) + more

    def _move(self, c):
        who, p = self.find_actor(c["who"]), self.part(c["part"])
        a, b = self.moment(p, c["from"]), self.moment(p, c["to"])
        if b - a < 12 * FRAME: raise CutError("A movement needs at least 0.2 seconds.")
        path = re.sub(r"\.paa$", "", str(c.get("file") or "").lower().lstrip("/"))
        if not re.fullmatch(r"(character/motion|own)/[\w/().\- ]{3,300}", path): raise CutError("No animation was chosen.")
        off, speed, loop = float(c.get("offset") or 0), float(c.get("speed") or 1), bool(c.get("loop"))
        blend = min(0.3, (b - a) / SECOND / 2)
        try:
            key, _size = self._body(who)
            own = path.startswith("own/")
            path = self.poses.path(path, key)
            clip = self.poses.load(path)
            if own: self.brought.add(path)
            if not 0 <= off < clip.seconds: raise CutError("The animation is only %.1f s long." % clip.seconds)
            here = self._stands(who, a)
            travels = off > 0 and self.poses.travels(path, key)
        except StageError as x: raise CutError("The movement for “%s” cannot be used: %s" % (c["who"].get("name"), x))
        step = stagepose.placed((float(c.get("side") or 0), 0, -float(c.get("ahead") or 0)), (0, float(c.get("turn") or 0), 0))
        self.know("TimelineSegmentNode_EventData", BODY)
        tracks = [(t, up) for t, up in self.event_tracks(BODY)]
        mine = [t for t, up in tracks if self.actor_of(up) is who]
        near = [s for t in mine for s in self.segments(t)] or [s for t, _up in tracks for s in self.segments(t)]
        if not near: raise CutError("Nobody moves in this scene, so there is no example for a movement in its files.")
        model = self.copy(min(near, key=lambda s: abs(start(s) - a)))
        t = mine[0] if mine else self.new_track(who, BODY)
        game = {o["_key"]: o for o in self.c.root.items("_timelineEventList")}
        g_model = game.get(model["_nodeId"])
        if g_model is None: raise CutError("The scene's two files do not fit together, so a movement cannot be put in.")
        g_model = self.c.copy(g_model)

        # what lies there now makes room
        out, notes, gone, places, extra = [], {}, [], [], 0
        for s in self.segments(t):
            if end(s) <= a or start(s) >= b: out.append(s); continue
            tail = None
            if end(s) > b:
                d, keep, begin = s.child("_eventData"), [], None
                try:
                    if self._travels(who, s): keep = self._go_on(who, s, b, end(s), b)
                    if d.get("_isLoop", 1):                       # a loop goes on where it is, it does not begin again
                        long = self.poses.load(_file(d)).seconds
                        begin = ((d["_startOffset"] or 0.0) + (b - start(s)) / SECOND * d.get("_playSpeed", 1.0)) % long if long > .1 else None
                except StageError: pass
                tail = self.trim(self.copy(s) if start(s) < a else s, b, end(s))
                d = tail.child("_eventData")
                d["_startBlendingTime"] = 0.3; tail["_fadeInLength"] = 1080
                if begin is not None: d["_startOffset"] = begin
                if keep: d["_useRelativeMoveControlBoneTransform"] = 1; places += keep
            if start(s) < a:
                was = s["_nodeId"]
                self.trim(s, start(s), a); self._mirror(s, None, notes); out.append(s)
                if tail is not None: tail["_nodeId"] = self._body_id(extra); extra += 1; self._mirror(tail, was, notes)
            elif tail is not None: self._mirror(tail, None, notes)
            else: gone.append(s["_nodeId"])
            if tail is not None: out.append(tail)
        self._new_game_events(notes)

        # the new one
        x, d = model, model.child("_eventData")
        x["_nodeId"] = self._body_id()
        for f in ("_additionalImpulseRadius", "_autoMovingBlendMaskPart", "_autoMovingSequencerFrame", "_disableCulling", "_endBlendingTime", "_movingImpulseLevel",
                  "_useMovingImpulse", "_useLookAtIK", "_useTransitionBlendFootStep", "_useFootIK", "_isLoop", "_playSpeed", "_startOffset", "_useRelativeMoveControlBoneTransform"):
            for o in (d, d.child("_gamePlayDataEvent"), g_model):
                if o is not None and o.has(f): o.drop(f)
        if x.has("_fadeOutLength"): x.drop("_fadeOutLength")
        for kl, _ks in self.keys(x): kl.set_items("_childNodeList", [])
        place(x, a, b)
        d["_startBlendingTime"] = blend; x["_fadeInLength"] = pieces(blend)
        d.child("_animationName")["_path"] = path + ".paa"
        g_model["_animationName"] = path + ".paa"
        for o in (d, g_model):
            if off: o["_startOffset"] = off
            if speed != 1: o["_playSpeed"] = speed
            if not loop: o["_isLoop"] = 0
        if travels: d["_useRelativeMoveControlBoneTransform"] = 1
        g = d.child("_gamePlayDataEvent")
        for o in (g, g_model):
            if o is None: continue
            o["_key"] = x["_nodeId"]; o["_targetActorNodeIdList"] = [who["_nodeId"]]
            _set(o, "_startTimePiece", a); o["_endTimePiece"] = b - 1
        self.c.root.set_items("_timelineEventList", self.c.root.items("_timelineEventList") + [g_model])
        self.put(t, out + [x])
        self._forget(gone)
        self._set_place(who, a, b, step @ here)
        for x in places: self._set_place(*x)
        self._link(t)

    def _link(self, track):
        """Every movement of a track names the one after it, so the game can load it in time."""
        row = self.segments(track)
        for s, n in zip(row, [x["_nodeId"] for x in row[1:]] + [NO_NEXT]):
            d = s.child("_eventData")
            if d is not None and d["_preloadAnimationNodeId"] != n: d["_preloadAnimationNodeId"] = n

    def _forget(self, gone):
        """Takes events out of the gameplay half. Their number is their place in its list, so the ones after them get a new one."""
        if not gone: return
        row, new = [], {}
        for o in self.c.root.items("_timelineEventList"):
            if o["_key"] in gone: continue
            new[o["_key"]] = GAME_ID + len(row); row.append(o)
        self.c.root.set_items("_timelineEventList", row)
        for o in row: _set(o, "_key", new[o["_key"]])
        stack = [self.q.root]
        while stack:
            o = stack.pop()
            for f in ("_nodeId", "_key", "_preloadAnimationNodeId"):
                if o.field(f) is not None and (o[f] or 0) in new and new[o[f]] != o[f]: o[f] = new[o[f]]
            stack.extend(o.children())

    # ---- which part comes next

    def _states(self):
        """Where each part's rules begin in the .pastage file: {name: (from, to)}."""
        found = []
        for i, p in enumerate(self.parts):
            raw = p["name"].encode()
            pat = struct.pack("<I", len(raw)) + raw
            at = found[-1][1] if found else 0
            while True:
                at = self.stage.find(pat, at)
                if at < 0: break
                n = at + len(pat)
                # a part's own name is followed by the number of its rules and then the first rule's text
                if n + 4 <= len(self.stage) and self.stage[n + 1:n + 4] == b"\0\0\0" and self.stage[at - 2:at] not in (b"\x02\x04", b"\x00\x04", b"\x02\x01", b"\x00\x01"):
                    found.append((p["name"], n)); break
                at += 1
            else: continue
        ends = [x[1] for x in found[1:]] + [len(self.stage)]
        return {name: (a, b) for (name, a), b in zip(found, ends)}

    def _rule(self, p):
        """The rule "when this part has ended": (place of its text, length, place of the target's text, target) or None."""
        span = self._states().get(p["name"])
        if not span: return None
        named = {m.group(1).strip() for m in map(BRANCH.match, self.tags(p)) if m}
        for m in re.finditer(rb"ExistTimeline\((\w+)\) && Timeline\.condition_timelineEnd\(\)", self.stage[span[0]:span[1]]):
            at = span[0] + m.start()
            n = struct.unpack_from("<I", self.stage, at - 4)[0]
            if n != len(m.group(0)): continue
            pat = struct.pack("<I", len(m.group(1))) + m.group(1)
            to = self.stage.find(pat, at + n, at + n + 60)
            if to > 0 and m.group(1).decode() in named: return at, n, to, m.group(1).decode()
        return None

    def follows(self, p):
        """{"part": the part that follows when this one has ended, "can": it can be changed}."""
        r = self._rule(p) if self.stage else None
        if r: return {"part": r[3], "can": True}
        t = [m.group(1).strip() for m in map(BRANCH.match, self.tags(p)) if m]
        return {"part": t[0] if t else "", "can": False}

    def _next(self, c):
        p, to = self.part(c["part"]), self.part(c["to"])["name"]
        r = self._rule(p)
        if not r: raise CutError("What follows the part “%s” is not a simple “when it has ended” rule, so it cannot be changed." % p["name"])
        at, n, tgt, old = r
        if old == to: return
        text = ("ExistTimeline(%s) && Timeline.condition_timelineEnd()" % to).encode()
        word = lambda b: struct.pack("<I", len(b)) + b
        self.stage = self.stage[:at - 4] + word(text) + self.stage[at + n:tgt] + word(to.encode()) + self.stage[tgt + 4 + len(old):]
        for o in (p["data"], p["game"]):
            if o is None or not o["_tagList"]: continue
            tags, done = list(o["_tagList"]), False
            for i, t in enumerate(tags):
                m = BRANCH.match(t)
                if m and m.group(1).strip() == old and not done:
                    tags[i] = t[:m.start(1)] + to + t[m.end(1):]; done = True
            o["_tagList"] = tags
        self.notes.append("What comes after this cutscene is changed. That can stop a quest from going on: keep a save from before it.")

    # ---- cutting out

    def _cuts(self, changes):
        out, by = [], {}
        for c in changes:
            p = self.part(c.get("part"))
            a, b = self.moment(p, c["from"]), self.moment(p, c["to"])
            if b - a < FRAME: raise CutError("A cut needs a stretch of time.")
            by.setdefault(p["name"], []).append(((a - p["a"]) // FRAME, (b - p["a"]) // FRAME))
            out.append((a, b))
        for name, new in by.items():
            p = self.of_part[name]
            if p["section"] is None: raise CutError("The part “%s” cannot be cut." % name)
            self.know("TimelineSkipFrameData")
            row = []
            for a, b in sorted(new + self._skips(p)):
                if row and a <= row[-1][1] + 1: row[-1][1] = max(row[-1][1], b)
                else: row.append([a, b])
            p["section"].set_items("_skipFrameDatas", [self.q.make("TimelineSkipFrameData", _skipStartFrame=a, _skipEndFrame=b) for a, b in row])
        return out

    # ---- more time at one moment

    def _hold(self, at, more):
        """Everything from `at` on comes `more` later. What is going on at that moment goes on: body movements do their last (or,
        when they have just begun, their next) seconds again at normal speed; the camera, faces and sounds last longer; a voice and its
        lips are left alone."""
        done, new_events, places = set(), {}, []
        for t, up in self.event_tracks("GameBodyAnimationEventData"):
            row, out = self.segments(t), []
            for s in row:
                d = s.child("_eventData")
                if d is None or d.get("_isLoop", 1) or not start(s) < at <= end(s): out.append(s); continue
                now = self._again(s, at, more, new_events, self.actor_of(up), places)
                done.update(id(x) for x in now); out += now
            self.put(t, out)
        for t, up in self.event_tracks("GameFaceAnimationEventData"):
            who, out = self.actor_of(up), []
            starts = [start(x[0]) for x in self.lines() if x[2] is who] if who is not None else []
            for s in self.segments(t):
                out.append(s)
                if not start(s) < at <= end(s): continue
                done.add(id(s))
                later = [x for x in starts if at <= x < end(s)]
                if not later or at >= end(s): continue
                rest = self.trim(self.copy(s), at, end(s), more)              # the lips of the lines after that moment
                self.trim(s, start(s), min(at + more, later[0], end(s)))
                done.add(id(rest)); out.append(rest)
            self.put(t, out)
        for f in (self.q, self.c):
            stack = [f.root]
            while stack:
                o = stack.pop()
                if id(o) in done: continue
                self._later(o, at, more, new_events if f is self.c else None)
                stack.extend(o.children())
        self._new_game_events(new_events)
        for x in places: self._set_place(*x)
        for p in self.parts: p["a"], p["b"] = start(p["data"]), (p["data"]["_endTimePiece"] or 0) + 1

    def _again(self, seg, at, more, new_events, who=None, places=None):
        """A body movement over a moment that gets longer: the segment cut into pieces that follow each other. Somebody who goes
        somewhere meanwhile needs a place for every piece (`places` gets them)."""
        s, e = start(seg), end(seg)
        d = seg.child("_eventData")
        speed, first = d.get("_playSpeed", 1.0), d["_startOffset"] or 0.0
        before, after = at - s, e - at
        back = before >= min(more, SECOND) or before >= after
        have = before if back else after
        if have < SECOND // 3:                                     # nothing to repeat: it simply lasts longer
            place(seg, s, e + more)
            self._mirror(seg, None, new_events)
            return [seg]
        n = max(1, math.ceil(more / have))
        w = math.ceil(more / n / FRAME) * FRAME
        cuts = [(s, 0)]                                            # (when a piece starts, where in the movement)
        if back:
            starts = [at + i * w for i in range(n)]
            cuts += [(x, before - w) for x in starts[:-1]] + [(starts[-1], before - (at + more - starts[-1]))]
        else:
            cuts += [(at + i * w, before) for i in range(1, n)] + [(at + more, before)]
        cuts.append((e + more, 0))
        ground = None
        try:
            if who is not None and self._travels(who, seg):
                ground = [x for (a, inside), (b, _x) in list(zip(cuts, cuts[1:]))[1:] for x in self._go_on(who, seg, s + inside, s + inside + b - a, a)]
                far = self._ground(who, seg, (before if back else before + have) / SECOND)[3, :3] - self._ground(who, seg, (before - w if back else before) / SECOND)[3, :3]
                if np.linalg.norm(far) > .5: self.notes.append("“%s” is on the way somewhere at that moment and goes those steps again in the added time." % (who["_nameForEditor"] or "Somebody"))
        except StageError: pass
        master = self.q.copy(seg)
        out = []
        for i, ((a, inside), (b, _x)) in enumerate(zip(cuts, cuts[1:])):
            x = seg if not i else self.copy(master)
            v = x.child("_eventData")
            for kl, ks in self.keys(x):                            # its switches (feet, look) are steps: those of that moment
                src = s + inside
                keep = [k for k in ks if src <= start(k) < src + (b - a)]
                if ks and start(ks[0]) < src and (not keep or start(keep[0]) > src): keep.insert(0, self._value_at(ks, src))
                for k in keep: _set(k, "_startTimePiece", start(k) + a - src)
                kl.set_items("_childNodeList", keep)
            place(x, a, b)
            if i and ground is not None: v["_useRelativeMoveControlBoneTransform"] = 1
            if i:
                v["_startOffset"] = first + inside / SECOND * speed
                v["_startBlendingTime"] = 0.5
                x["_fadeInLength"] = 1800
                x["_nodeId"] = GAME_ID + len(self.c.root.items("_timelineEventList")) + sum(1 for v in new_events.values() if v[0] is not None)
                self._mirror(x, seg["_nodeId"], new_events)
            else: self._mirror(x, None, new_events)
            if i < len(cuts) - 2:
                x.drop("_fadeOutLength")
                if v.field("_endBlendingTime") is not None: v.drop("_endBlendingTime")
            out.append(x)
        if ground: places += ground
        last = master.child("_eventData")["_preloadAnimationNodeId"]
        for x, y in zip(out, out[1:]): x.child("_eventData")["_preloadAnimationNodeId"] = y["_nodeId"]
        if last is not None: out[-1].child("_eventData")["_preloadAnimationNodeId"] = last
        return out

    def _mirror(self, seg, copy_of, new_events):
        """Notes for the gameplay half how a body segment now runs."""
        d = seg.child("_eventData")
        g = d.child("_gamePlayDataEvent")
        if g is not None:
            g["_key"] = seg["_nodeId"]
            _set(g, "_startTimePiece", start(seg)); g["_endTimePiece"] = end(seg) - 1
            if d.has("_startOffset") and g.field("_startOffset") is not None: g["_startOffset"] = d["_startOffset"]
        new_events[seg["_nodeId"]] = (copy_of, start(seg), end(seg) - 1, d["_startOffset"])

    def _new_game_events(self, new_events):
        row = list(self.c.root.items("_timelineEventList"))
        by = {o["_key"]: o for o in row}
        for key, (copy_of, a, b, offset) in sorted(new_events.items()):
            o = by.get(key)
            if o is None:
                if copy_of is None or copy_of not in by: continue                    # the game's own half does not have it either
                o = self.c.copy(by[copy_of]); o["_key"] = key; row.append(o); by[key] = o
            _set(o, "_startTimePiece", a); o["_endTimePiece"] = b
            if offset is not None and o.field("_startOffset") is not None: o["_startOffset"] = offset
        self.c.root.set_items("_timelineEventList", row)

    def _later(self, o, at, more, new_events):
        """Moves the times of one object: a start from `at` on, and an end that lies after `at` or right at it."""
        f = o.file.fields[o.cls]
        if o.name == "TimelineKeyFrameListNode" or o.name == "TimelineNewKeyFrameListNode": self._keys_later(o, at, more)
        if "KeyFrame" in o.name: return
        if new_events is not None and o.name == "GameData_TimelineEvent_BodyAnimation" and o["_key"] in new_events: return
        if "_startTimePiece" not in f and "_endTimePiece" not in f: return
        a = start(o)
        if "_timePieceLength" in f: b = end(o)
        elif "_endTimePiece" in f: b = (o["_endTimePiece"] or 0) + 1
        else: b = None
        na = a + more if a >= at else a
        nb = b if b is None else b + more if b > at or b == at and b >= a else b
        if o.name in ("TimelineSectionSegmentNode", "GameData_Timeline"): self._part_later(o, a, b, at, more)
        if na != a: o["_startTimePiece"] = na
        if b is None: return
        if "_timePieceLength" in f:
            if nb - na != b - a: o["_timePieceLength"] = nb - na - 1
        elif nb != b: o["_endTimePiece"] = nb - 1

    @staticmethod
    def _part_later(o, a, b, at, more):
        """Times inside a part that are counted from its start, in frames: its own cuts and where it begins."""
        if not a < at < b: return
        rel, add = (at - a) / FRAME, more // FRAME
        for x in o.items("_skipFrameDatas") if o.field("_skipFrameDatas") is not None else ():
            for n, late in (("_skipStartFrame", lambda v: v >= rel), ("_skipEndFrame", lambda v: v > rel)):
                if late(x[n] or 0): x[n] = (x[n] or 0) + add
        if o.has("_startOffsetFrame") and o["_startOffsetFrame"] > rel: o["_startOffsetFrame"] += add
        if o.has("_startOffsetTimePiece") and o["_startOffsetTimePiece"] > at - a: o["_startOffsetTimePiece"] += more

    def _keys_later(self, kl, at, more):
        """The keys of a curve from `at` on come later. Between the two keys around that moment it moves that much slower, except
        where the curve jumps (a camera cut inside one curve): there it stays where it is until the jump."""
        ks = kl.items("_childNodeList")
        i = next((n for n, k in enumerate(ks) if start(k) >= at), len(ks))
        jump = None
        if 0 < i < len(ks) and "Float" in ks[i].name:
            a, b = ks[i - 1], ks[i]
            gap = start(b) - start(a)
            if gap <= 3 * FRAME and (a["_value"] or 0) != (b["_value"] or 0): jump = (a, gap)
            else:
                r = gap / (gap + more)
                if a["_outerTangent"]: a["_outerTangent"] = a["_outerTangent"] * r
                if b["_innerTangent"]: b["_innerTangent"] = b["_innerTangent"] * r
        for k in ks[i:]: k["_startTimePiece"] = start(k) + more
        if jump:
            k = self.q.copy(jump[0])
            if (k["_nodeId"] or 0): k["_nodeId"] = self.new_id()
            k["_startTimePiece"] = start(jump[0]) + more
            for f in ("_innerTangent",): k.drop(f)
            jump[0].drop("_outerTangent")
            kl.set_items("_childNodeList", ks[:i] + [k] + ks[i:])

    # ------------------------------------------------------------------------------------------------ the result

    def files(self):
        """The three files with the changes, each read back whole before it is given out."""
        try:
            q, c = self.q.write(), self.c.write()
            SceneFile(q), SceneFile(c)
        except (SceneError, struct.error) as x:
            raise CutError("The changed scene could not be written (%s)." % x)
        return {".paseq": q, ".paseqc": c, ".pastage": self.stage}


def _file(d):
    """The animation of a movement: its path in the game, without the ending."""
    a = d.child("_animationName")
    return re.sub(r"\.paa$", "", ((a["_path"] if a is not None else "") or "").lower().lstrip("/"))


def _motion(d): return _file(d).rsplit("/", 1)[-1]


def _sound(seg):
    d = seg.child("_eventData")
    a = d.child("_audioEvent") if d is not None else None
    return (a["_soundEventName"] if a is not None else "") or ""
