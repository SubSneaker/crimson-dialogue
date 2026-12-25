"""Packs and rotations of anything: the one-time move into packs (on a copy of realistic data), the three kinds of
line in one search, sharing packs (.zip round trip, bad packs, same id), author mode, installing two packs into a
temporary mods folder, and how rotations of conversations, lines and packs are written for the plugin (stable ids,
only the rotation's rules). Temporary folders only: never the real data, game, mod package or mods folder."""
import contextlib
import http.client
import io
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
import zipfile

from fixture import FAKE_VGM, build_fake
import banter
import cdb
import convs
import packs
import recordings as rm
import recordings_install as inst
import settings as settings_mod
import studio as studio_mod
from studio import App, make_server
from test_recordings import make_wav, speechlike

HELLO = {"speaker": "Kliff", "lineKey": "aidialogstringinfo_hello_00001", "voice": "unique_kliff"}       # "Hello there."
WHERE = {"speaker": "Oongka", "lineKey": "aidialogstringinfo_reply_following_43210", "voice": "unique_oongka"}  # "Where to?"
ROAD = {"name": "Road chatter", "trigger": {"kind": "interval", "minMinutes": 8, "maxMinutes": 15},
        "when": {"combat": "calm"}, "chancePercent": 70, "cooldownMinutes": 2, "order": "in_order"}
ID_OK = re.compile(r"^[A-Za-z0-9_]{1,40}$")          # src\convo.inc IdOk


def wav(seconds=1.0):
    return make_wav(speechlike(seconds))


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.TemporaryDirectory()
        cls.game, cls.db, _ = build_fake(cls.root.name)

    @classmethod
    def tearDownClass(cls):
        cls.root.cleanup()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "data")
        self.mod = os.path.join(self.tmp.name, "modpacks")          # the CDBanter mod package (a stand-in)
        self.bridge = os.path.join(self.tmp.name, "bridge", "CDBanter")
        self.mods = os.path.join(self.tmp.name, "mods")
        os.makedirs(os.path.dirname(self.bridge))
        os.makedirs(self.mods)
        settings_mod.save(self.data, dict(settings_mod.DEFAULTS, gameDir=self.game, bridgeDir=self.bridge,
                                          packsDir=self.mod))
        self.apps = []

    def tearDown(self):
        for a in self.apps:
            a.db.close()
        self.tmp.cleanup()

    def app(self, data=None):
        a = App(data or self.data, db_path=self.db, audio_tool=[sys.executable, FAKE_VGM])
        self.apps.append(a)
        return a

    def game_file(self):
        with open(os.path.join(self.bridge, "conversations.json"), encoding="utf-8") as f:
            return json.load(f)

    @staticmethod
    def author(app, on=True):
        app.settings["authorMode"] = on

    def mod_pack(self, app, name="CDBanter core"):
        """A pack of the mod package with one line, one conversation and one rotation, made in author mode."""
        self.author(app)
        p = app.library.create_pack(name, tier="cdbanter")
        line = app.recordings.store.add(wav(), "core line.wav", speaker="Oongka", caption="Onward.", pack=p["id"])
        c = app.store.create({"name": "Core talk", "pack": p["id"], "steps": [WHERE, rm.step_for(line, "eng")],
                              "trigger": {"kind": "combat_end"}, "chancePercent": 40, "setFlags": ["core_done"]})
        r = app.store.create_rotation(dict(ROAD, name="Core rotation", pack=p["id"]), members=[c["id"]])
        self.author(app, False)
        return p, line, c, r


# ---------------------------------------------------------------------------------------------- moving in
class Migration(Base):
    """The studio before packs kept everything in data\\conversations.json and data\\recordings\\."""

    def old_studio(self):
        os.makedirs(os.path.join(self.data, "recordings"))
        st = rm.Store(os.path.join(self.tmp.name, "scratch"))      # only to make a real recording's files
        rec = st.add(wav(), "kliff thinks.wav", speaker="Kliff", caption="I wonder.")
        rdir = os.path.join(self.data, "recordings")
        for sub in ("preview", "game", "originals"):
            os.makedirs(os.path.join(rdir, sub))
        shutil.copy2(st.path("preview", rec), os.path.join(rdir, "preview", rec["id"] + ".wav"))
        shutil.copy2(st.path("game", rec), os.path.join(rdir, "game", rm.game_file_name(rec)))
        shutil.copy2(st.path("original", rec), os.path.join(rdir, "originals", rec["id"] + ".wav"))
        old_rec = {k: v for k, v in rec.items() if k not in ("pack", "tier")}
        with open(os.path.join(rdir, "recordings.json"), "w", encoding="utf-8") as f:
            json.dump({"version": 1, "items": [old_rec]}, f)
        with open(os.path.join(rdir, "options.json"), "w", encoding="utf-8") as f:
            json.dump({"service": "deepl", "translateInto": ["ger"]}, f)
        rec_step = dict(rm.step_for(rec, "eng"))
        rec_step.pop("texts")
        old = {"contract": 2, "defaults": {"minGapSeconds": 120},
               "areas": [{"id": "a_market", "name": "Market", "shape": "circle", "center": [1, 2], "radius": 30},
                         {"id": "a_shared", "name": "Shared", "shape": "circle", "center": [9, 9], "radius": 5}],
               "rotations": [dict(ROAD, id="r_road", enabled=True, notes="")],
               "conversations": [
                   {"id": "c_1296", "name": "Greeting", "pack": "main", "steps": [HELLO],
                    "trigger": {"kind": "companion_joined", "who": ["Oongka"]}, "when": {"inAreas": ["a_shared"]}},
                   {"id": "c_road1", "name": "Road 1", "pack": "Road talk", "steps": [WHERE],
                    "trigger": {"kind": "rotation"}, "rotation": "r_road", "when": {"present": ["Damian"]},
                    "repeat": {"mode": "once"}, "setFlags": ["road1"]},
                   {"id": "c_road2", "name": "Road 2", "pack": "Road talk", "steps": [HELLO, rec_step],
                    "trigger": {"kind": "rotation"}, "rotation": "r_road"},
                   {"id": "c_mono", "name": "Monologue", "pack": "Kliff_monologue", "steps": [rec_step],
                    "trigger": {"kind": "enter_area", "areas": ["a_market"]}, "when": {"notInAreas": ["a_shared"]}},
                   {"id": "c_old", "name": "Old shape", "pack": "Road talk", "steps": [HELLO],     # studio 0.1
                    "trigger": {"kind": "zone", "x": 1, "y": 2, "z": 3, "radius": 40, "once": True},
                    "conditions": {"speakersPresent": ["Kliff"], "cooldownMinutes": 10, "chancePercent": 50}},
               ]}
        with open(os.path.join(self.data, "conversations.json"), "w", encoding="utf-8") as f:
            json.dump(old, f)
        return rec, old

    def test_move_into_packs_with_backup_and_the_same_game_file(self):
        rec, old = self.old_studio()
        # what studio 0.4 wrote for the game, for comparison
        a = self.app()
        m = a.migration
        self.assertEqual(m["before"], {"conversations": 5, "areas": 2, "rotations": 1, "rotationMembers": 2, "recordings": 1,
                                       "stepsWithRecordings": 2, "packLabels": ["Kliff_monologue", "Road talk", "main"]})
        self.assertEqual(m["after"], {"my_lines": {"lines": 1, "conversations": 1, "areas": 1, "rotations": 0},
                                      "road_talk": {"lines": 0, "conversations": 3, "areas": 0, "rotations": 1},
                                      "kliff_monologue": {"lines": 0, "conversations": 1, "areas": 1, "rotations": 0}})
        # the backup holds the old files exactly; the old files are gone; options moved
        backup = os.path.join(self.data, "backup-before-packs")
        with open(os.path.join(backup, "conversations.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), old)
        self.assertTrue(os.path.isfile(os.path.join(backup, "recordings", "game", rm.game_file_name(rec))))
        self.assertFalse(os.path.exists(os.path.join(self.data, "conversations.json")))
        self.assertFalse(os.path.exists(os.path.join(self.data, "recordings")))
        self.assertEqual(a.recordings.options()["translateInto"], ["ger"])
        # packs: names from the labels, "main" became "My lines"
        names = {p["id"]: (p["name"], p["tier"]) for p in a.library.packs()}
        self.assertEqual(names, {"my_lines": ("My lines", "yours"), "road_talk": ("Road talk", "yours"),
                                 "kliff_monologue": ("Kliff_monologue", "yours")})
        # the rotation lists its members; on their own they start only by hand (their own rules are kept)
        r = a.store.rotations()[0]
        self.assertEqual((r["pack"], r["members"]), ("road_talk", [{"type": "conversation", "id": "c_road1"},
                                                                    {"type": "conversation", "id": "c_road2"}]))
        c1 = a.store.get("c_road1")
        self.assertEqual((c1["trigger"], c1["when"], c1["repeat"]["mode"], c1["pack"]),
                         ({"kind": "manual"}, {"present": ["Damian"]}, "once", "road_talk"))
        self.assertEqual(a.store.get("c_old")["trigger"]["kind"], "near_point")     # 0.1 shapes are converted too
        self.assertEqual(a.store.defaults()["minGapSeconds"], 120)
        # the recording is a line of "My lines" with all three files
        line = a.recordings.store.get(rec["id"])
        self.assertEqual((line["pack"], line["tier"], line["lineKey"]), ("my_lines", "yours", rec["lineKey"]))
        for kind in ("preview", "game", "original"):
            self.assertTrue(os.path.isfile(a.recordings.store.path(kind, line)), kind)
        # the game file: the same conversations as before; the members with the rotation's start, and (web tool 0.8.0,
        # CONTRACT.md 6l) their own chance and "how often"; by hand on their own, so backups of the rotation
        f = self.game_file()
        by = {c["id"]: c for c in f["conversations"]}
        self.assertEqual(sorted(by), ["c_1296", "c_mono", "c_old", "c_road1", "c_road2"])
        self.assertEqual(f["rotations"], [convs.rotation_for_plugin(dict(ROAD, id="r_road", enabled=True))])
        self.assertEqual([a_["id"] for a_ in f["areas"]], ["a_shared", "a_market"])
        for cid in ("c_road1", "c_road2"):
            own = convs.clean(a.store.get(cid), a.spec)
            self.assertEqual({k: by[cid][k] for k in ("trigger", "rotation", "when", "chancePercent", "repeat", "priority")},
                             {"trigger": {"kind": "rotation"}, "rotation": "r_road", "when": {},
                              "chancePercent": own["chancePercent"], "repeat": own["repeat"], "priority": 0})
            self.assertNotIn("rotationRole", by[cid])
        self.assertEqual(by["c_road1"]["repeat"]["mode"], "once")
        self.assertEqual(by["c_road1"]["setFlags"], ["road1"])
        self.assertEqual([c["id"] for c in f["conversations"] if c.get("rotation")], ["c_road1", "c_road2"])  # member order
        self.assertEqual(by["c_road2"]["steps"][1]["soundFormat"], 1)
        self.assertEqual(by["c_mono"]["trigger"], {"kind": "enter_area", "areas": ["a_market"]})
        self.assertEqual(by["c_1296"]["when"], {"inAreas": ["a_shared"]})
        # once only: a second start finds library.json and changes nothing
        before = sorted(os.listdir(self.data))
        b = self.app()
        self.assertIsNone(b.migration)
        self.assertEqual(sorted(os.listdir(self.data)), before)

    def test_an_unfinished_move_starts_again_from_the_old_files(self):
        rec, old = self.old_studio()
        os.makedirs(os.path.join(self.data, "packs", "half_done"))
        with open(os.path.join(self.data, "packs", "half_done", "pack.json"), "w") as f:
            f.write("{}")
        a = self.app()
        self.assertEqual(a.migration["before"]["conversations"], 5)
        self.assertNotIn("half_done", a.library.ids())
        self.assertTrue(os.path.isdir(os.path.join(self.data, "backup-before-packs", "packs-unfinished", "half_done")))

    def test_a_new_studio_has_an_empty_my_lines(self):
        a = self.app()
        self.assertIsNone(a.migration["backup"])
        self.assertEqual([(p["id"], p["name"], p["counts"]["conversations"]) for p in a.library.listing()["packs"]],
                         [("my_lines", "My lines", 0)])


# ---------------------------------------------------------------------------------------------- one library
class Library(Base):
    def test_three_kinds_in_one_search(self):
        a = self.app()
        p, core_line, _c, _r = self.mod_pack(a)
        mine = a.recordings.store.add(wav(), "x.wav", speaker="Kliff", caption="Hello from me, there.")
        # without a tier: the game's lines only, as before (with the same extra fields)
        res = a.search_lines({"q": "hello"})
        self.assertTrue(res["items"] and all(not d["custom"] and d["tier"] == "game" for d in res["items"]))
        # all three
        res = a.search_lines({"q": "hello there", "tier": "all"})
        self.assertEqual([(d["tier"], d["custom"]) for d in res["items"]][:1], [("yours", True)])
        self.assertIn("game", [d["tier"] for d in res["items"]])
        self.assertEqual(res["counts"]["yours"], 1)
        item = res["items"][0]
        self.assertEqual(item["step"], rm.step_for(a.recordings.store.get(mine["id"]), "eng"))   # the same step as before
        self.assertEqual((item["packName"], item["tierName"], item["category"], item["bridge"], item["readOnly"]),
                         ("My lines", "Yours", "Your line", "Kliff", False))
        # by tier, speaker, pack
        res = a.search_lines({"tier": "cdbanter"})
        self.assertEqual([(d["key"], d["tierName"], d["readOnly"]) for d in res["items"]], [(core_line["lineKey"], "Original Pack", True)])
        self.assertEqual(a.search_lines({"tier": "cdbanter,yours", "speaker": "Kliff"})["total"], 1)
        self.assertEqual(a.search_lines({"tier": "all", "pack": p["id"]})["counts"], {"game": 0, "cdbanter": 1, "yours": 0} | {"game": a.search_lines({"tier": "game"})["total"]})
        self.assertEqual(a.search_lines({"tier": "yours", "kind": "1000000"})["total"], 0)   # kinds of line: game only
        # paging runs through both parts
        everything = a.search_lines({"tier": "all", "limit": "500"})
        page = a.search_lines({"tier": "all", "offset": "1", "limit": "2"})
        self.assertEqual([d["id"] for d in page["items"]], [d["id"] for d in everything["items"][1:3]])
        # /api/resolve knows recorded lines too
        self.assertEqual(a.custom_by_key(mine["lineKey"])["id"], mine["id"])

    def test_author_mode_and_my_own_copy(self):
        a = self.app()
        p, line, c, r = self.mod_pack(a)
        with self.assertRaises(convs.ReadOnlyError) as cm:
            a.store.update(c["id"], dict(c, name="Mine now"))
        self.assertIn("make your own copy", str(cm.exception).lower())
        for call in (lambda: a.recordings.store.update(line["id"], {"name": "x"}),
                     lambda: a.recordings.store.delete(line["id"]),
                     lambda: a.recordings.store.add(wav(), "y.wav", pack=p["id"]),
                     lambda: a.store.delete(c["id"]),
                     lambda: a.store.set_members(r["id"], add=[HELLO | {"type": "line"}]),
                     lambda: a.library.delete_pack(p["id"]),
                     lambda: a.library.create_pack("Another", tier="cdbanter")):
            with self.assertRaises(convs.ReadOnlyError):
                call()
        self.assertEqual(a.store.get(c["id"])["name"], "Core talk")
        # make my own copy: into "My lines", changeable, in no rotation
        mine = a.store.copy_to(c["id"])
        self.assertEqual((mine["pack"], mine["name"]), ("my_lines", "Core talk (my copy)"))
        self.assertEqual(a.store.update(mine["id"], dict(mine, name="Mine"))["name"], "Mine")
        self.assertNotIn(mine["id"], a.store.usage()["playsThrough"])
        rc = a.store.copy_rotation_to(r["id"])
        self.assertEqual((rc["pack"], rc["members"]), ("my_lines", r["members"]))
        # everything the page loads says what is read only
        e = a.everything()
        ro = {x["id"]: x["readOnly"] for x in e["items"]}
        self.assertEqual((ro[c["id"]], ro[mine["id"]]), (True, False))
        self.assertEqual([x["readOnly"] for x in e["packs"]], [True, False])
        # author mode on: the mod package can be changed
        self.author(a)
        self.assertEqual(a.store.update(c["id"], dict(c, name="Core talk 2"))["name"], "Core talk 2")
        self.assertEqual(a.recordings.store.update(line["id"], {"name": "Onward"})["name"], "Onward")
        with open(os.path.join(self.mod, p["id"], "pack.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["conversations"][0]["name"], "Core talk 2")

    def test_packs_on_off_and_the_default_pack(self):
        a = self.app()
        c = a.store.create({"name": "x", "steps": [HELLO], "pack": "Night talk"})      # a new name makes a pack
        self.assertEqual(c["pack"], "night_talk")
        self.assertEqual(a.store.create({"name": "y", "steps": [HELLO]})["pack"], "my_lines")
        self.assertEqual(a.store.create({"name": "z", "steps": [HELLO], "pack": "main"})["pack"], "my_lines")
        a.publish(force=True)
        self.assertEqual(len(self.game_file()["conversations"]), 3)
        a.library.set_on("night_talk", False)
        a.publish(force=True)
        self.assertEqual([x["name"] for x in self.game_file()["conversations"]], ["y", "z"])  # sends nothing
        self.assertEqual(a.store.bulk([c["id"]], "pack", "My lines"), 1)                     # moved by name
        with self.assertRaises(packs.PackError):
            a.library.delete_pack("my_lines")
        a.library.delete_pack("night_talk")
        self.assertEqual(a.library.ids(), ["my_lines"])


# ---------------------------------------------------------------------------------------------- sharing packs
class Sharing(Base):
    def full_pack(self, a):
        p = a.library.create_pack("Road chatter", author="Tester", description="Remarks for the road.")
        pid = p["id"]
        l1 = a.recordings.store.add(wav(), "C:\\Users\\Someone\\Desktop\\long road.wav", speaker="Kliff",
                                    caption="A long road.", pack=pid)
        l2 = a.recordings.store.add(wav(0.5), "b.wav", speaker="Damian", caption="Hm.", pack=pid)
        area = a.store.create_area({"name": "Bend", "shape": "circle", "center": [5, 5], "radius": 20, "pack": pid})
        c = a.store.create({"name": "Road talk", "pack": pid, "steps": [HELLO, rm.step_for(l1, "eng")],
                            "trigger": {"kind": "enter_area", "areas": [area["id"]]}})
        r = a.store.create_rotation(dict(ROAD, pack=pid, when={"notInAreas": [area["id"]]}),
                                    members=[c["id"], {"type": "line", "lineKey": l2["lineKey"], "custom": True},
                                             dict(WHERE, type="line"), {"type": "pack", "id": pid}])
        return pid, l1, l2, area, c, r

    def test_export_import_round_trip(self):
        a = self.app()
        pid, l1, l2, area, c, r = self.full_pack(a)
        name, data = a.library.export_zip(pid)
        self.assertEqual(name, "road_chatter.zip")
        z = zipfile.ZipFile(io.BytesIO(data))
        files = sorted(z.namelist())
        self.assertEqual(files, sorted([f"{pid}/pack.json", f"{pid}/sounds/{l1['id']}.wav", f"{pid}/sounds/{l2['id']}.wav",
                                        f"{pid}/game/{rm.game_file_name(l1)}", f"{pid}/game/{rm.game_file_name(l2)}"]))
        meta = json.loads(z.read(f"{pid}/pack.json"))
        text = z.read(f"{pid}/pack.json").decode("utf-8")
        for private in ("Someone", "Desktop", "addedAt", "createdMs", "updatedMs", "sourceExt", self.tmp.name.split(os.sep)[-1]):
            self.assertNotIn(private, text)
        self.assertEqual((meta["format"], meta["id"], meta["name"], meta["author"]), (1, pid, "Road chatter", "Tester"))
        self.assertEqual(meta["rotations"][0]["members"], r["members"])
        self.assertTrue(all(zi.date_time == (1980, 1, 1, 0, 0, 0) for zi in z.infolist()))
        # into another studio: the same pack
        other = os.path.join(self.tmp.name, "other")
        settings_mod.save(other, dict(settings_mod.load(self.data), bridgeDir=os.path.join(self.tmp.name, "b2", "CDBanter")))
        b = self.app(other)
        rep = b.import_pack(data)
        self.assertTrue(rep["imported"])
        self.assertEqual((rep["renamed"], rep["pack"]["counts"]), ({}, {"lines": 2, "conversations": 1, "areas": 1, "rotations": 1, "cutscenes": 0}))
        got = b.library.get(pid)
        self.assertEqual([x["lineKey"] for x in got["lines"]], [l1["lineKey"], l2["lineKey"]])
        self.assertEqual(b.store.get(c["id"])["steps"][1]["lineKey"], l1["lineKey"])
        with open(b.recordings.store.path("game", b.recordings.store.get(l1["id"])), "rb") as f1, \
                open(a.recordings.store.path("game", l1), "rb") as f2:
            self.assertEqual(f1.read(), f2.read())
        self.assertFalse(os.path.exists(os.path.join(other, "packs", pid, "originals")))
        # the same id again: asks first
        rep = b.import_pack(data)
        self.assertEqual((rep["needsChoice"], rep["imported"], rep["canReplace"]), (True, False, True))
        # keep both: a new pack id, and new ids for everything another pack already uses (references follow)
        rep = b.import_pack(data, mode="keep")
        new = rep["pack"]["id"]
        self.assertEqual((new, rep["pack"]["name"]), ("road_chatter_2", "Road chatter (2)"))
        self.assertEqual(sorted(rep["renamed"]), ["areas", "conversations", "lineKeys", "lines", "rotations"])
        p2 = b.library.get(new)
        c2, r2, a2 = p2["conversations"][0], p2["rotations"][0], p2["areas"][0]
        k2 = {x["lineKey"] for x in p2["lines"]}
        self.assertNotEqual(c2["id"], c["id"])
        self.assertEqual(c2["trigger"]["areas"], [a2["id"]])
        self.assertEqual(r2["when"], {"notInAreas": [a2["id"]]})
        self.assertIn(c2["steps"][1]["lineKey"], k2)
        self.assertEqual([m.get("id") or m.get("lineKey") for m in r2["members"]],
                         [c2["id"], rep["renamed"]["lineKeys"][l2["lineKey"]], WHERE["lineKey"], new])
        for x in p2["lines"]:
            self.assertTrue(os.path.isfile(b.recordings.store.path("game", dict(x, pack=new))))
        # replace: the old one goes, its things keep their ids
        meta["name"] = "Road chatter, second edition"
        meta["conversations"][0]["name"] = "Road talk 2"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z2:
            for n in z.namelist():
                z2.writestr(n, json.dumps(meta) if n.endswith("pack.json") else z.read(n))
        rep = b.import_pack(buf.getvalue(), mode="replace")
        self.assertEqual((rep["pack"]["id"], rep["pack"]["name"], rep["renamed"]), (pid, "Road chatter, second edition", {}))
        self.assertEqual(b.store.get(c["id"])["name"], "Road talk 2")
        self.assertEqual(len(b.library.ids()), 3)
        # a pack folder works as well
        folder = os.path.join(self.tmp.name, "unzipped")
        z.extractall(folder)
        rep = b.import_pack(os.path.join(folder, pid), mode="keep")
        self.assertTrue(rep["imported"])

    def bad(self, a, files, words, mode=None):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for n, d in files.items():
                z.writestr(n, d if isinstance(d, bytes) else json.dumps(d) if isinstance(d, dict) else d)
        with self.assertRaises(packs.PackError) as cm:
            a.library.import_pack(buf.getvalue(), a.spec, mode=mode)
        for w in words if isinstance(words, (list, tuple)) else [words]:
            self.assertIn(w, str(cm.exception))
        for jargon in ("JSON", "wem", "Traceback", "KeyError"):
            self.assertNotIn(jargon, str(cm.exception))
        return str(cm.exception)

    def test_bad_packs_are_refused_in_plain_words(self):
        a = self.app()
        pid, l1, l2, area, c, r = self.full_pack(a)
        _name, good = a.library.export_zip(pid)
        z = zipfile.ZipFile(io.BytesIO(good))
        files = {n: z.read(n) for n in z.namelist()}
        meta = json.loads(files[f"{pid}/pack.json"])
        with self.assertRaises(packs.PackError) as cm:
            a.library.import_pack(b"this is not a zip", a.spec)
        self.assertIn("not a pack", str(cm.exception))
        self.bad(a, {"readme.txt": "hello"}, "no pack.json")
        self.bad(a, {"../evil/pack.json": meta}, "outside")
        self.bad(a, {"pack.json": "{broken"}, "cannot be read")
        self.bad(a, {"pack.json": dict(meta, format=99)}, "newer Crimson Dialogue Studio")
        self.bad(a, {"pack.json": dict(meta, format=None)}, "not a Crimson Dialogue pack")
        self.bad(a, {"pack.json": dict(meta, id="Bad Id!")}, "small letters")
        missing = {k: v for k, v in files.items() if "/game/" not in k}
        self.bad(a, missing, "the sound file for the game is missing")
        broken = dict(files)
        broken[f"{pid}/sounds/{l1['id']}.wav"] = b"RIFF0000WAVEnothing"
        self.bad(a, broken, "not a readable WAV file")
        twice = dict(files)
        twice[f"{pid}/pack.json"] = dict(meta, lines=meta["lines"] + meta["lines"][:1])
        self.bad(a, twice, "used twice")
        conv_bad = dict(files)
        conv_bad[f"{pid}/pack.json"] = dict(meta, conversations=[dict(meta["conversations"][0], chancePercent=300)])
        self.bad(a, conv_bad, ["Dialogue “Road talk”", "Chance"])
        rot_bad = dict(files)
        rot_bad[f"{pid}/pack.json"] = dict(meta, rotations=[dict(meta["rotations"][0], members=[{"type": "conversation", "id": "c_gone"}])])
        self.bad(a, rot_bad, "does not exist")
        # a problem anywhere: nothing at all was added
        self.assertEqual(a.library.ids(), ["my_lines", pid])
        self.assertEqual([n for n in os.listdir(os.path.join(self.data, "packs")) if n.startswith(".")], [])
        # a CDBanter pack with the same id cannot be replaced by a user
        self.author(a)
        a.library.create_pack("Core", tier="cdbanter", pid="core")
        self.author(a, False)
        core = dict(files)
        core[f"{pid}/pack.json"] = dict(meta, id="core")
        self.bad(a, core, "cannot be replaced", mode="replace")

    def test_through_the_server(self):
        a = self.app()
        pid, *_ = self.full_pack(a)
        srv = make_server(a, 0)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def call(method, path, body=None, raw=None):
                h = {"Host": f"127.0.0.1:{port}"}
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
                data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
                c.request(method, path, body=data, headers=h)
                r = c.getresponse()
                payload = r.read()
                c.close()
                return r.status, r.getheader("Content-Type"), payload
            s, ctype, data = call("GET", f"/api/packs/{pid}/export")
            self.assertEqual((s, ctype), (200, "application/zip"))
            s, _t, body = call("POST", "/api/packs/import", raw=data)
            self.assertEqual((s, json.loads(body)["needsChoice"]), (200, True))
            s, _t, body = call("POST", "/api/packs/import?mode=keep", raw=data)
            self.assertEqual((s, json.loads(body)["pack"]["id"]), (200, "road_chatter_2"))
            s, _t, body = call("POST", "/api/packs/import", raw=b"nope")
            self.assertEqual(s, 400)
            self.assertIn("not a pack", json.loads(body)["error"])
            s, _t, body = call("GET", "/api/packs")
            d = json.loads(body)
            self.assertEqual([p["id"] for p in d["packs"]], ["my_lines", pid, "road_chatter_2"])
            self.assertEqual(d["packs"][1]["inRotations"][0]["name"], "Road chatter")
            s, _t, body = call("PUT", "/api/packs/road_chatter_2", {"on": False, "name": "Second road"})
            self.assertEqual((s, json.loads(body)["item"]["on"], json.loads(body)["item"]["name"]), (200, False, "Second road"))
            s, _t, body = call("DELETE", "/api/packs/road_chatter_2")
            self.assertEqual(s, 409)
            s, _t, body = call("DELETE", "/api/packs/road_chatter_2?force=1")
            self.assertEqual(s, 200)
            s, _t, body = call("POST", "/api/packs", {"name": "Camp fire"})
            self.assertEqual(json.loads(body)["item"]["id"], "camp_fire")
            # the line library through /api/lines
            s, _t, body = call("GET", "/api/lines?tier=yours&q=long")
            self.assertEqual([d["name"] for d in json.loads(body)["items"]], ["long road"])
            # a read-only change is refused with a plain message
            self.author(a)
            p = a.library.create_pack("Core", tier="cdbanter")
            cc = a.store.create({"name": "Core", "pack": p["id"], "steps": [HELLO]})
            self.author(a, False)
            s, _t, body = call("PUT", f"/api/conversations/{cc['id']}", dict(cc, name="x"))
            self.assertEqual(s, 403)
            self.assertIn("own copy", json.loads(body)["error"])
            s, _t, body = call("POST", f"/api/conversations/{cc['id']}/copy", {})
            self.assertEqual((s, json.loads(body)["item"]["pack"]), (200, "my_lines"))
        finally:
            srv.shutdown()
            srv.server_close()


# ---------------------------------------------------------------------------------------------- into the game
class Install(Base):
    def test_two_folders_switched_off_packs_and_the_old_folder(self):
        a = self.app()
        p, core_line, _c, _r = self.mod_pack(a)
        mine = a.recordings.store.add(wav(), "m.wav", speaker="Kliff", caption="Mine.")
        night = a.library.create_pack("Night")
        late = a.recordings.store.add(wav(), "n.wav", speaker="Damian", caption="Late.", pack=night["id"])
        # what the studio installed before packs
        old = os.path.join(self.mods, "CDBanter Recordings")
        os.makedirs(os.path.join(old, "files", "sound", "windows", "english(us)"))
        with open(os.path.join(old, "files", "sound", "windows", "english(us)", "cdb_kliff_uold.wem"), "wb") as f:
            f.write(b"old")
        with open(os.path.join(old, "mod.json"), "w") as f:
            json.dump(inst.LEGACY_MOD_JSON, f)
        os.makedirs(os.path.join(self.mods, "Other Mod"))
        with open(os.path.join(self.mods, "Other Mod", "keep.wem"), "wb") as f:
            f.write(b"other")
        langs = ["english(us)", "korean"]
        store = a.recordings.store
        plan = inst.plan(store, self.mods, langs)
        self.assertEqual(len(plan["write"]), 6)        # three lines, two languages
        self.assertEqual([(f["name"], f["lines"]) for f in plan["folders"]], [("Crimson Dialogue My Lines", 2), ("Crimson Dialogue Lines", 1)])
        self.assertEqual(plan["legacy"]["remove"], sorted(["mod.json", os.path.join("files", "sound", "windows", "english(us)", "cdb_kliff_uold.wem")]))
        with self.assertRaises(inst.InstallError):
            inst.install(store, self.mods, langs, is_game_running=lambda: True)
        self.assertFalse(os.path.exists(os.path.join(self.mods, "Crimson Dialogue Lines")))
        res = inst.install(store, self.mods, langs, is_game_running=lambda: False)
        self.assertIn("“Crimson Dialogue My Lines” and “Crimson Dialogue Lines”", res["message"])
        self.assertIn("CDBanter Recordings", res["message"])
        sound = lambda folder, rec, lang="korean": os.path.join(self.mods, folder, "files", "sound", "windows", lang, rm.game_file_name(rec))
        self.assertTrue(os.path.isfile(sound("Crimson Dialogue Lines", core_line)))
        self.assertTrue(os.path.isfile(sound("Crimson Dialogue My Lines", mine)))
        self.assertTrue(os.path.isfile(sound("Crimson Dialogue My Lines", late)))
        self.assertFalse(os.path.exists(old))                                        # emptied and gone
        with open(os.path.join(self.mods, "Other Mod", "keep.wem"), "rb") as f:
            self.assertEqual(f.read(), b"other")                                     # nobody else's files
        self.assertTrue(inst.plan(store, self.mods, langs)["nothingToDo"])
        self.assertEqual(set(inst.state_by_line_key(store, self.mods, langs).values()), {"installed"})
        # a switched-off pack: its lines are taken out on the next install
        a.library.set_on(night["id"], False)
        self.assertEqual(inst.state_by_line_key(store, self.mods, langs)[late["lineKey"]], "off")
        plan = inst.plan(store, self.mods, langs)
        self.assertEqual(len(plan["remove"]), 2)
        inst.install(store, self.mods, langs, is_game_running=lambda: False)
        self.assertFalse(os.path.exists(sound("Crimson Dialogue My Lines", late)))
        # two lines with the same file name (only possible by hand): the second is left out, and said so
        a.library.set_on(night["id"], True)
        a.library.update(night["id"], lambda d: d["lines"][0].update(lineKey=mine["lineKey"], voice="cdb_kliff", speaker="Kliff"))
        shutil.copy2(store.path("game", mine), store.path("game", dict(store.get(late["id"]))))
        plan = inst.plan(store, self.mods, langs)
        self.assertEqual(len(plan["problems"]), 1)
        self.assertIn("same file name", plan["problems"][0])


# ---------------------------------------------------------------------------------------------- rotations of anything
class Rotations(Base):
    def setup_things(self, a):
        self.author(a)
        core = a.library.create_pack("Core", tier="cdbanter")
        self.author(a, False)
        road = a.library.create_pack("Road")
        line = a.recordings.store.add(wav(), "r.wav", speaker="Damian", caption="Dust everywhere.", pack=road["id"])
        c1 = a.store.create({"name": "Greeting", "steps": [HELLO], "trigger": {"kind": "combat_end"},
                             "when": {"present": ["Damian"], "questsDone": [1000597]}, "chancePercent": 30,
                             "repeat": {"mode": "once"}, "priority": 5, "setFlags": ["greeted"], "clearFlags": ["x"]})
        c2 = a.store.create({"name": "Road talk", "pack": road["id"], "steps": [WHERE], "trigger": {"kind": "interval",
                             "minMinutes": 5, "maxMinutes": 9}})
        r1 = a.store.create_rotation(dict(ROAD, name="Road chatter"), members=[
            c1["id"], dict(HELLO, type="line"), {"type": "line", "lineKey": line["lineKey"], "custom": True},
            {"type": "pack", "id": road["id"]}])
        r2 = a.store.create_rotation(dict(ROAD, name="Fights", trigger={"kind": "combat_start"}, order="shuffle"),
                                     members=[{"type": "conversation", "id": c1["id"]}])
        return core, road, line, c1, c2, r1, r2

    def test_each_kind_of_member_as_the_plugin_reads_it(self):
        a = self.app()
        core, road, line, c1, c2, r1, r2 = self.setup_things(a)
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        f = self.game_file()
        self.assertEqual([r["id"] for r in f["rotations"]], [r1["id"], r2["id"]])
        self.assertNotIn("members", json.dumps(f["rotations"]))
        rot = {}
        for c in f["conversations"]:
            self.assertRegex(c["id"], ID_OK)
            rot.setdefault(c.get("rotation"), []).append(c)
        self.assertEqual(rot.get(None), None)                       # everything plays through a rotation here
        road_plays = rot[r1["id"]]
        # 1. a conversation: its own id (first rotation), its flags, its priority (plugin 0.7.10: a member's priority
        #    decides which one the rotation picks), and from web tool 0.8.0 (CONTRACT.md 6l) its own chance and "how
        #    often"; its own start (a fight being over) is another kind than the rotation's, so it plays at its own moment
        g = road_plays[0]
        self.assertEqual(g, {"id": c1["id"], "name": "Greeting", "enabled": True, "notes": "", "pack": "my_lines",
                             "steps": [dict(HELLO, pauseBeforeMs=0, durationMs=1000, text="Hello there.")],
                             "trigger": {"kind": "rotation"}, "when": {}, "chancePercent": 30,
                             "repeat": {"mode": "once", "times": 1, "cooldownMinutes": 0}, "priority": 5,
                             "setFlags": ["greeted"], "clearFlags": ["x"], "rotation": r1["id"],
                             "rotationRole": "own", "ownStart": {"kind": "combat_end"}})
        # 2. one of the game's lines: a conversation of one step, under an id of its own
        g = road_plays[1]
        self.assertEqual(g, {"id": convs.member_game_id(r1["id"], "line:unique_kliff:aidialogstringinfo_hello_00001"),
                             "name": "Kliff: Hello there.", "enabled": True, "notes": "", "pack": "my_lines",
                             "steps": [{"speaker": "Kliff", "lineKey": HELLO["lineKey"], "voice": "unique_kliff",
                                        "text": "Hello there.", "pauseBeforeMs": 0, "durationMs": 1000}],
                             "trigger": {"kind": "rotation"}, "when": {}, "chancePercent": 100,
                             "repeat": {"mode": "always", "times": 1, "cooldownMinutes": 0}, "priority": 0,
                             "setFlags": [], "clearFlags": [], "rotation": r1["id"]})
        # 3. a recorded line of a pack: the step recordings.step_for makes
        g = road_plays[2]
        self.assertEqual(g["id"], convs.member_game_id(r1["id"], "custom:" + line["lineKey"]))
        self.assertEqual(g["steps"], [dict(rm.step_for(a.recordings.store.get(line["id"]), "eng"), pauseBeforeMs=0)])
        self.assertEqual((g["name"], g["pack"], g["steps"][0]["soundFormat"]), ("Damiane: Dust everywhere.", road["id"], 1))
        # 4. a pack: its conversations, then its lines (the line already listed is not listed twice)
        self.assertEqual([x["id"] for x in road_plays[3:]], [c2["id"]])
        self.assertEqual(road_plays[3]["trigger"], {"kind": "rotation"})
        self.assertEqual(len(road_plays), 4)
        # an item in two rotations: one copy per rotation, the second under a stable id of its own
        fights = rot[r2["id"]]
        self.assertEqual([x["id"] for x in fights], [convs.member_game_id(r2["id"], f"conversation:{c1['id']}")])
        self.assertEqual((fights[0]["name"], fights[0]["setFlags"]), ("Greeting", ["greeted"]))
        # it plays at its own moment only once (through the first rotation): in the second it is a backup, and the save
        # report says so
        self.assertNotIn("rotationRole", fights[0])
        self.assertEqual((fights[0]["chancePercent"], fights[0]["repeat"]["mode"]), (30, "once"))
        self.assertEqual([(n["rotation"], n["id"]) for n in p["memberNotes"]], [(r2["id"], c1["id"])])
        self.assertIn("already plays at its own start through the rotation “Road chatter”", p["memberNotes"][0]["note"])
        # the studio keeps their own rules
        self.assertEqual((a.store.get(c1["id"])["chancePercent"], a.store.get(c2["id"])["trigger"]["kind"]), (30, "interval"))
        self.assertEqual(a.store.usage()["playsThrough"], {c1["id"]: [r1["id"], r2["id"]], c2["id"]: [r1["id"]]})
        self.assertEqual(a.last_names[fights[0]["id"]], "Greeting")

    def test_ids_stay_the_same_and_new_pack_content_joins_by_itself(self):
        a = self.app()
        core, road, line, c1, c2, r1, r2 = self.setup_things(a)
        a.publish(force=True)
        first = [c["id"] for c in self.game_file()["conversations"]]
        a.store.create({"name": "Unrelated", "steps": [WHERE]})
        a.store.update_rotation(r1["id"], dict(r1, name="Renamed", chancePercent=50))
        a.publish(force=True)
        second = [c["id"] for c in self.game_file()["conversations"]]
        self.assertEqual([i for i in second if i in first], first)
        # something new in the pack plays in the rotation without touching the rotation
        c3 = a.store.create({"name": "New road talk", "pack": road["id"], "steps": [HELLO]})
        a.publish(force=True)
        f = self.game_file()
        self.assertIn((c3["id"], r1["id"]), [(c["id"], c.get("rotation")) for c in f["conversations"]])
        # the pack switched off: its conversations and lines are not sent, the rotation's other members stay
        a.library.set_on(road["id"], False)
        a.publish(force=True)
        ids = [c["id"] for c in self.game_file()["conversations"]]
        self.assertNotIn(c2["id"], ids)
        self.assertNotIn(convs.member_game_id(r1["id"], "custom:" + line["lineKey"]), ids)
        self.assertIn(c1["id"], ids)
        # out of every rotation: its own start applies again
        a.library.set_on(road["id"], True)
        a.store.set_members(r1["id"], remove=[{"type": "pack", "id": road["id"]}])
        a.publish(force=True)
        own = next(c for c in self.game_file()["conversations"] if c["id"] == c2["id"])
        self.assertEqual((own["trigger"]["kind"], own.get("rotation")), ("interval", None))

    def test_a_rotation_in_a_switched_off_pack_lets_its_members_play_alone(self):
        a = self.app()
        night = a.library.create_pack("Night")
        c = a.store.create({"name": "Alone", "steps": [HELLO], "trigger": {"kind": "combat_end"}})
        r = a.store.create_rotation(dict(ROAD, pack=night["id"]), members=[c["id"]])
        a.publish(force=True)
        self.assertEqual(self.game_file()["conversations"][0]["rotation"], r["id"])
        a.library.set_on(night["id"], False)
        a.publish(force=True)
        f = self.game_file()
        self.assertEqual((f["conversations"][0]["trigger"], "rotations" in f), ({"kind": "combat_end"}, False))

    def test_older_shapes_still_work(self):
        a = self.app()
        r = a.store.create_rotation(ROAD)
        c = a.store.create({"name": "x", "steps": [HELLO], "trigger": {"kind": "interval", "minMinutes": 3, "maxMinutes": 4}})
        # the page before members existed: "when its rotation picks it" on the conversation
        a.store.update(c["id"], dict(c, trigger={"kind": "rotation"}, rotation=r["id"]))
        got = a.store.get(c["id"])
        self.assertEqual((got["trigger"]["kind"], a.store.usage()["rotations"][r["id"]]), ("interval", [c["id"]]))
        with self.assertRaises(convs.ValidationError) as cm:
            a.store.create({"name": "y", "steps": [HELLO], "trigger": {"kind": "rotation"}, "rotation": "r_gone"})
        self.assertIn("does not exist", cm.exception.errors["rotation"])
        # the page's rotation editor sends the rotation back with old members: they do not undo a change
        a.store.set_members(r["id"], add=[dict(WHERE, type="line")])
        stale = dict(r, members=[])
        self.assertEqual(len(a.store.update_rotation(r["id"], stale)["members"]), 2)
        # a pack file of the older shape
        rep = a.store.import_many([{"id": "c_p1", "name": "p1", "steps": [HELLO], "trigger": {"kind": "rotation"},
                                    "rotation": "r_new"}], rotations=[dict(ROAD, id="r_new")])
        self.assertEqual((rep["added"], rep["rotationsAdded"]), (["c_p1"], ["r_new"]))
        self.assertEqual(next(x for x in a.store.rotations() if x["id"] == "r_new")["members"], [{"type": "conversation", "id": "c_p1"}])

    def test_member_checks_in_words(self):
        errs = {}
        convs.clean_members([{"type": "song"}, {"type": "line", "lineKey": "a b"}, {"type": "line", "lineKey": "k"},
                             {"type": "line", "lineKey": "k", "voice": "v", "speaker": "Bob"}, {"type": "pack", "id": "Bad"},
                             "c_ok", "c_ok"], errs)
        self.assertEqual(sorted(errs), [f"members[{i}]" for i in range(5)])
        self.assertIn("dialogues, single lines and whole packs", errs["members[0]"])
        self.assertIn("voice", errs["members[2]"])
        self.assertIn("Kliff, Oongka, Damiane", errs["members[3]"])
        self.assertEqual(convs.clean_members(["c_ok", "c_ok", {"type": "conversation", "id": "c_ok"}], {}),
                         [{"type": "conversation", "id": "c_ok"}])
        with self.assertRaises(ValueError):
            convs.clean_member({"type": "conversation", "id": "c_x"}, {"conversations": set()})
        self.assertEqual(convs.member_game_id("r_road", "custom:u1"), convs.member_game_id("r_road", "custom:u1"))
        self.assertNotEqual(convs.member_game_id("r_road", "custom:u1"), convs.member_game_id("r_other", "custom:u1"))
        self.assertRegex(convs.member_game_id("r_" + "x" * 38, "line:" + "v" * 80 + ":" + "k" * 120), r"^c_m[0-9a-f]{12}$")

    def test_saying_a_recorded_line_in_the_game_and_hand_copied_packs(self):
        from bridge import now_ms, write_json_atomic
        a = self.app()
        line = a.recordings.store.add(wav(), "k.wav", speaker="Kliff", caption="Over here.")

        def plugin(supports):
            os.makedirs(self.bridge, exist_ok=True)
            write_json_atomic(os.path.join(self.bridge, "state.json"), {
                "contract": 2, "plugin": "test", "updatedMs": now_ms(), "ready": True, "problem": "",
                "supports": supports, "speakers": []})
        plugin(["say_line"])
        with self.assertRaises(Exception) as cm:
            a.route("POST", "/api/game/request", {}, {"action": "say_line", "lineKey": line["lineKey"], "soundFormat": 1})
        self.assertIn("cannot play recorded lines", str(cm.exception.message))
        plugin(["say_line", "sound_format"])
        req = a.route("POST", "/api/game/request", {}, {"action": "say_line", "lineKey": line["lineKey"], "voice": "cdb_kliff"})["request"]
        self.assertEqual({k: req[k] for k in ("speaker", "voice", "lineKey", "text", "soundFormat")},
                         {"speaker": "Kliff", "voice": "cdb_kliff", "lineKey": line["lineKey"], "text": "Over here.", "soundFormat": 1})
        # a pack folder copied by hand: the same ids twice; the game gets each id once and the rest is listed
        a.store.create({"id": "c_twice", "name": "Twice", "steps": [HELLO]})
        shutil.copytree(os.path.join(self.data, "packs", "my_lines"), os.path.join(self.data, "packs", "my_copy"))
        p = a.publish(force=True)
        self.assertEqual([c["id"] for c in self.game_file()["conversations"]], ["c_twice"])
        self.assertEqual([x["id"] for x in p["leftOut"]], ["c_twice"])

    def test_too_many_for_the_game_is_said(self):
        a = self.app()
        big = a.library.create_pack("Big")
        a.library.update(big["id"], lambda d: d["conversations"].extend(
            {"id": f"c_b{i}", "name": f"b{i}", "steps": [HELLO], "trigger": {"kind": "manual"}} for i in range(260)))
        a.store.create_rotation(dict(ROAD, name="One"), members=[{"type": "pack", "id": big["id"]}])
        a.store.create_rotation(dict(ROAD, name="Two"), members=[{"type": "pack", "id": big["id"]}])
        import studio as studio_mod
        self.assertEqual((studio_mod.GAME_MAX_CONVERSATIONS, studio_mod.GAME_MAX_ROTATIONS), (10000, 10000))  # the plugin's limits
        old = studio_mod.GAME_MAX_CONVERSATIONS
        studio_mod.GAME_MAX_CONVERSATIONS = 500           # (a smaller limit here, so the test stays quick)
        try:
            p = a.publish(force=True)
        finally:
            studio_mod.GAME_MAX_CONVERSATIONS = old
        self.assertEqual(p["count"], 520)
        self.assertIn("at most 500 dialogues", p["warnings"][0])
        self.assertEqual(a.publish(force=True)["warnings"], [])


# ---------------------------------------------------------------------------------------------- what the page asks for
class PageCalls(Base):
    """The server parts the Packs page and the editors use (web tool 0.5.0 and 0.5.1)."""

    def test_move_a_line_to_another_pack(self):
        a = self.app()
        road = a.library.create_pack("Road")
        line = a.recordings.store.add(wav(), "k.wav", speaker="Kliff", caption="Onward.")
        c = a.store.create({"name": "Uses it", "steps": [rm.step_for(line, "eng")]})
        r = a.store.create_rotation(ROAD, members=[{"type": "line", "lineKey": line["lineKey"], "custom": True}])
        old_files = [a.recordings.store.path(k, line) for k in ("preview", "game", "original")]
        d = a.route("POST", f"/api/recordings/{line['id']}/move", {}, {"pack": "Road"})
        moved = d["item"]
        self.assertEqual((moved["pack"], moved["packName"], moved["lineKey"]), (road["id"], "Road", line["lineKey"]))
        self.assertFalse(any(os.path.exists(p) for p in old_files))
        got = a.recordings.store.get(line["id"])
        self.assertTrue(all(os.path.isfile(a.recordings.store.path(k, got)) for k in ("preview", "game", "original")))
        self.assertEqual([x["lineKey"] for x in a.library.get(road["id"])["lines"]], [line["lineKey"]])
        self.assertEqual(a.library.get("my_lines")["lines"], [])
        # what uses it still finds it, also in the game's file
        a.publish(force=True)
        f = self.game_file()
        by = {x["id"]: x for x in f["conversations"]}
        self.assertEqual(by[c["id"]]["steps"][0]["lineKey"], line["lineKey"])
        self.assertIn(convs.member_game_id(r["id"], "custom:" + line["lineKey"]), by)
        # a line of the CDBanter pack cannot be moved (and nothing can be moved into it)
        _p, core_line, _c, _r = self.mod_pack(a)
        with self.assertRaises(convs.ReadOnlyError):
            a.recordings.store.move(core_line["id"], "my_lines")
        with self.assertRaises(convs.ReadOnlyError):
            a.recordings.store.move(line["id"], _p["id"])
        with self.assertRaises(rm.RecordingError):
            a.recordings.store.move(line["id"], "")

    def test_author_mode_through_settings_and_what_the_page_reads(self):
        a = self.app()
        p, line, c, r = self.mod_pack(a)
        info = a.info()
        self.assertEqual((info["version"], info["packsFolder"]), (studio_mod.VERSION, self.mod))
        e = a.everything()
        self.assertTrue(next(x for x in e["items"] if x["id"] == c["id"])["readOnly"])
        self.assertTrue(next(x for x in e["rotations"] if x["id"] == r["id"])["readOnly"])
        a.route("PUT", "/api/settings", {}, {"authorMode": True})
        e = a.everything()
        self.assertFalse(next(x for x in e["items"] if x["id"] == c["id"])["readOnly"])
        self.assertEqual((e["authorMode"], [x["readOnly"] for x in e["packs"]]), (True, [False, False]))
        a.route("PUT", "/api/settings", {}, {"authorMode": False})
        self.assertTrue(a.everything()["packs"][0]["readOnly"])
        # the Lines tab: a recorded line carries the step it makes and whether its pack is on
        a.library.set_on(p["id"], False)
        item = a.search_lines({"tier": "cdbanter"})["items"][0]
        self.assertEqual((item["packOn"], item["readOnly"], item["step"]["soundFormat"]), (False, True, 1))

    def test_where_a_line_is_used(self):
        """Web tool 0.5.1: a line plays only inside a conversation or a rotation; the page shows where each one is."""
        a = self.app()
        road = a.library.create_pack("Road")
        line = a.recordings.store.add(wav(), "k.wav", speaker="Kliff", caption="Onward.", pack=road["id"])
        u = a.route("GET", "/api/lines/used-in", {"lineKey": [line["lineKey"]], "custom": ["1"]}, None)
        self.assertEqual((u["used"], u["conversations"], u["rotations"], u["viaPack"], u["pack"]),
                         (False, [], [], [], road["id"]))
        # in a conversation, in a rotation by itself, and in a rotation as part of its whole pack
        c = a.store.create({"name": "Uses it", "pack": "Road", "steps": [HELLO, rm.step_for(line, "eng")]})
        r1 = a.store.create_rotation(dict(ROAD, name="Lines"), members=[{"type": "line", "lineKey": line["lineKey"], "custom": True}])
        r2 = a.store.create_rotation(dict(ROAD, name="Whole pack"), members=[{"type": "pack", "id": road["id"]}])
        u = a.line_used_in({"lineKey": line["lineKey"], "custom": True})
        self.assertTrue(u["used"])
        self.assertEqual(([x["id"] for x in u["conversations"]], [x["id"] for x in u["rotations"]],
                          [x["id"] for x in u["viaPack"]]), ([c["id"]], [r1["id"]], [r2["id"]]))
        self.assertEqual(u["conversations"][0], {"id": c["id"], "name": "Uses it", "pack": road["id"]})
        # a game line: by its voice and line id (the speaker alone is enough too)
        g = a.route("GET", "/api/lines/used-in", {"voice": [HELLO["voice"]], "lineKey": [HELLO["lineKey"]]}, None)
        self.assertEqual(([x["id"] for x in g["conversations"]], g["viaPack"], g["key"]),
                         ([c["id"]], [], f"line:{HELLO['voice']}:{HELLO['lineKey']}"))
        self.assertEqual(a.line_used_in({"speaker": "Kliff", "lineKey": HELLO["lineKey"]})["key"], g["key"])
        # the index comes with every change to the conversations, so the page always shows the current state
        d = a.route("PUT", f"/api/conversations/{c['id']}", {}, dict(c, steps=[HELLO]))
        self.assertNotIn("custom:" + line["lineKey"], d["usage"]["lineSteps"])
        self.assertEqual(d["usage"]["lineSteps"][g["key"]], [c["id"]])
        self.assertEqual(d["usage"]["lineIn"]["custom:" + line["lineKey"]], [r1["id"]])
        self.assertIn("usage", a.route("POST", "/api/conversations/bulk", {}, {"ids": [c["id"]], "action": "disable"}))
        self.assertNotIn("usage", a.route("POST", "/api/conversations/check", {}, c))
        # a deleted line, or no line at all, is said in words
        with self.assertRaises(studio_mod.ApiError) as e:
            a.line_used_in({"lineKey": "zzz", "custom": True})
        self.assertEqual((e.exception.status, e.exception.message), (404, "This custom line no longer exists."))
        with self.assertRaises(studio_mod.ApiError):
            a.line_used_in({})

    def test_a_line_as_a_remark_of_its_own(self):
        """"Make it a dialogue of its own": a dialogue with just this line, in the line's pack, opened so its start
        can be picked; it is written for the game like any dialogue."""
        a = self.app()
        road = a.library.create_pack("Road")
        lone = a.recordings.store.add(wav(), "l.wav", speaker="Oongka", caption="Hm.", pack=road["id"])
        d = a.route("POST", "/api/conversations/from-line", {}, {"line": {"lineKey": lone["lineKey"], "custom": True}})
        item = d["item"]
        self.assertEqual((item["pack"], item["name"], len(item["steps"]), item["trigger"]["kind"], item["enabled"]),
                         (road["id"], "Oongka: Hm.", 1, "manual", True))
        st = item["steps"][0]
        self.assertEqual((st["speaker"], st["voice"], st["lineKey"], st["soundFormat"], st["pauseBeforeMs"]),
                         ("Oongka", lone["voice"], lone["lineKey"], 1, 0))
        self.assertEqual(d["usage"]["lineSteps"]["custom:" + lone["lineKey"]], [item["id"]])
        self.assertTrue(d["publish"]["ok"])
        self.assertIn(item["id"], {x["id"] for x in self.game_file()["conversations"]})
        # a game line, into a pack that is named
        d = a.route("POST", "/api/conversations/from-line", {},
                    {"line": {"voice": HELLO["voice"], "lineKey": HELLO["lineKey"]}, "pack": road["id"]})
        self.assertEqual((d["item"]["pack"], d["item"]["name"], d["item"]["steps"][0]["speaker"]),
                         (road["id"], "Kliff: Hello there.", "Kliff"))
        # a line of a CDBanter pack (read only): the dialogue goes into "My lines"; never into the CDBanter pack itself
        p, core_line, _c, _r = self.mod_pack(a)
        d = a.route("POST", "/api/conversations/from-line", {}, {"line": {"lineKey": core_line["lineKey"], "custom": True}})
        self.assertEqual(d["item"]["pack"], "my_lines")
        with self.assertRaises(convs.ReadOnlyError):
            a.route("POST", "/api/conversations/from-line", {}, {"line": {"lineKey": core_line["lineKey"], "custom": True},
                                                                "pack": p["id"]})
        # its own name when one is given; through the server's address as the page calls it
        d = a.route("POST", "/api/conversations/from-line", {}, {"line": {"lineKey": lone["lineKey"], "custom": True},
                                                                "name": "New dialogue"})
        self.assertEqual(d["item"]["name"], "New dialogue")

    def test_names_of_rotation_copies_in_the_game_panel(self):
        from bridge import now_ms, write_json_atomic
        a = self.app()
        c = a.store.create({"name": "Greeting", "steps": [HELLO]})
        r1 = a.store.create_rotation(dict(ROAD, name="One"), members=[c["id"]])
        r2 = a.store.create_rotation(dict(ROAD, name="Two"), members=[c["id"]])
        a.publish(force=True)
        copy_id = convs.member_game_id(r2["id"], "conversation:" + c["id"])
        os.makedirs(self.bridge, exist_ok=True)
        write_json_atomic(os.path.join(self.bridge, "state.json"), {
            "contract": 2, "plugin": "test", "updatedMs": now_ms(), "ready": True, "problem": "", "supports": [],
            "speakers": [], "recent": [{"ms": now_ms(), "id": copy_id, "what": "played"}],
            "waiting": [{"id": copy_id, "forSeconds": 2}]})
        st = a.game_status()
        self.assertEqual((st["recent"][0]["name"], st["waiting"][0]["name"]), ("Greeting", "Greeting"))
        self.assertTrue(r1)

    def test_coming_up_in_the_game_panel(self):
        """state.json now.comingUp (what the plugin expects to play next): soonest first, names filled in for rotation
        copies, entries without a time last; without it (an older plugin) an empty list."""
        from bridge import now_ms, write_json_atomic
        a = self.app()
        c = a.store.create({"name": "Greeting", "steps": [HELLO]})
        r = a.store.create_rotation(dict(ROAD, name="Road"), members=[c["id"]])
        r2 = a.store.create_rotation(dict(ROAD, name="Second"), members=[c["id"]])
        a.publish(force=True)
        copy_id = convs.member_game_id(r2["id"], "conversation:" + c["id"])
        os.makedirs(self.bridge, exist_ok=True)
        state = {"contract": 2, "plugin": "test", "updatedMs": now_ms(), "ready": True, "problem": "", "supports": [],
                 "speakers": [], "now": {"inPlay": True}}
        write_json_atomic(os.path.join(self.bridge, "state.json"), state)
        self.assertEqual(a.game_status()["comingUp"], [])
        state["now"]["comingUp"] = [
            {"id": "c_late", "name": "When you enter Pailune", "isRotation": False, "text": "entering a place", "inSeconds": None},
            {"id": r["id"], "name": "Road", "isRotation": True, "text": "every 8 to 15 minutes", "inSeconds": 400},
            {"id": copy_id, "isRotation": False, "text": "", "inSeconds": 30},
            "broken", {"name": "no id"}]
        write_json_atomic(os.path.join(self.bridge, "state.json"), state)
        cu = a.game_status()["comingUp"]
        self.assertEqual([e["id"] for e in cu], [copy_id, r["id"], "c_late"])
        self.assertEqual([e["name"] for e in cu], ["Greeting", "Road", "When you enter Pailune"])
        self.assertTrue(cu[1]["isRotation"])
        state["now"]["comingUp"] = "not a list"
        write_json_atomic(os.path.join(self.bridge, "state.json"), state)
        self.assertEqual(a.game_status()["comingUp"], [])

    def test_time_of_day_and_weather_for_the_game_and_the_page(self):
        """Web tool 0.5.2: what the page gets to show them, how they are written for the game (CONTRACT.md 1 and 6c),
        and the game's time, weather and "held back" in the game panel."""
        from bridge import now_ms, write_json_atomic
        a = self.app()
        info = a.info()
        self.assertEqual([o["label"] for o in info["weatherKinds"]], ["Rain", "Snow", "Wind", "Fog", "Clouds", "Dry", "Storm"])
        self.assertEqual([o["value"] for o in info["dayPhases"]], ["dawn", "day", "dusk", "night"])
        self.assertIn({"name": "time", "label": "Time of day, weather and body temperature"}, info["conditionGroups"])
        wc = next(t for t in info["triggers"] if t["kind"] == "weather_change")
        self.assertEqual([o["label"] for o in wc["fields"][0]["options"]][-2:], ["Dry", "Storm"])
        c = a.store.create({"name": "Rain at night", "steps": [HELLO], "trigger": {"kind": "weather_change", "weather": ["rainy"]},
                            "when": {"dayPhaseIs": ["night"], "timeBetween": {"from": "22:00", "to": "2:00"}}})
        r = a.store.create_rotation(dict(ROAD, name="Dusk", trigger={"kind": "day_phase", "phases": ["dusk"]}, when={"weatherIsNot": ["sunny"]}),
                                    members=[dict(HELLO, type="line")])
        a.publish(force=True)
        f = self.game_file()
        g = next(x for x in f["conversations"] if x["id"] == c["id"])
        self.assertEqual((g["trigger"], g["when"]), ({"kind": "weather_change", "weather": ["rainy"]},
                                                     {"timeBetween": {"from": "22:00", "to": "02:00"}, "dayPhaseIs": ["night"]}))
        gr = next(x for x in f["rotations"] if x["id"] == r["id"])
        self.assertEqual((gr["trigger"], gr["when"]), ({"kind": "day_phase", "phases": ["dusk"]}, {"weatherIsNot": ["sunny"]}))
        # the game panel: the game's clock and weather as the plugin wrote them, and what holds every start back
        os.makedirs(self.bridge, exist_ok=True)
        now = {"inPlay": True, "time": {"text": "22:14", "minutes": 1334, "phase": "night", "day": 37, "standsStill": False, "fixedHere": False},
               "weather": {"kinds": ["rainy", "cloudy"], "changing": False, "forSeconds": 42}, "comingUp": [],
               "heldBack": "quiet time after the game talked: 0:06 left"}
        state = {"contract": 2, "plugin": "0.7.2", "updatedMs": now_ms(), "ready": True, "problem": "", "supports": [], "speakers": [], "now": now}
        write_json_atomic(os.path.join(self.bridge, "state.json"), state)
        st = a.game_status()
        self.assertEqual((st["now"]["time"]["text"], st["now"]["weather"]["kinds"], st["heldBack"]),
                         ("22:14", ["rainy", "cloudy"], "quiet time after the game talked: 0:06 left"))
        for hb in (None, "", 5):
            now["heldBack"] = hb
            now["time"] = now["weather"] = None       # not known right now
            write_json_atomic(os.path.join(self.bridge, "state.json"), state)
            st = a.game_status()
            self.assertEqual((st["heldBack"], st["now"]["time"], st["now"]["weather"]), (None, None, None))

    def test_body_temperature_for_the_game_and_the_page(self):
        """Web tool 0.6.3: what the page gets to show the stages, how the start and the conditions are written for the
        game (CONTRACT.md 1 and 6d), and the body temperature in the game panel (now.temperature, plugin 0.7.4)."""
        from bridge import now_ms, write_json_atomic
        a = self.app()
        info = a.info()
        self.assertEqual([o["label"] for o in info["temperatureStages"]],
                         ["Frozen solid", "Freezing", "Cold", "Normal", "Hot", "Overheating", "On fire"])
        self.assertEqual([o["value"] for o in info["temperatureStages"]],
                         ["frozen", "freezing", "cold", "normal", "hot", "overheating", "burning"])
        self.assertIn({"name": "timeweather", "label": "Time of day, weather and body temperature"}, info["triggerGroups"])
        tc = next(t for t in info["triggers"] if t["kind"] == "temperature_change")
        self.assertEqual([o["label"] for o in tc["fields"][0]["options"]][-1], "On fire")
        self.assertEqual([c["name"] for c in info["conditions"] if c["name"].startswith("temperature")], ["temperatureIs", "temperatureIsNot"])
        c = a.store.create({"name": "Freezing", "steps": [HELLO], "trigger": {"kind": "temperature_change", "temperature": ["frozen", "freezing"]},
                            "when": {"temperatureIsNot": ["normal"], "present": ["Oongka"]}})
        r = a.store.create_rotation(dict(ROAD, name="Heat", trigger={"kind": "temperature_change", "temperature": []},
                                         when={"temperatureIs": ["overheating", "burning"]}), members=[dict(HELLO, type="line")])
        a.publish(force=True)
        f = self.game_file()
        g = next(x for x in f["conversations"] if x["id"] == c["id"])
        self.assertEqual((g["trigger"], g["when"]), ({"kind": "temperature_change", "temperature": ["frozen", "freezing"]},
                                                     {"present": ["Oongka"], "temperatureIsNot": ["normal"]}))
        gr = next(x for x in f["rotations"] if x["id"] == r["id"])
        self.assertEqual((gr["trigger"], gr["when"]), ({"kind": "temperature_change", "temperature": []},
                                                       {"temperatureIs": ["overheating", "burning"]}))
        # the game panel: the stage as the plugin wrote it; null while not known; missing with an older plugin
        os.makedirs(self.bridge, exist_ok=True)
        now = {"inPlay": True, "playingAs": "Kliff", "temperature": {"stage": "cold", "changing": False, "forSeconds": 42}, "comingUp": []}
        state = {"contract": 2, "plugin": "0.7.4", "updatedMs": now_ms(), "ready": True, "problem": "",
                 "supports": ["when:temperatureIs", "when:temperatureIsNot", "trigger:temperature_change"], "speakers": [], "now": now}
        write_json_atomic(os.path.join(self.bridge, "state.json"), state)
        st = a.game_status()
        self.assertEqual(st["now"]["temperature"], {"stage": "cold", "changing": False, "forSeconds": 42})
        self.assertIn("trigger:temperature_change", st["supports"])
        now["temperature"] = None
        write_json_atomic(os.path.join(self.bridge, "state.json"), state)
        self.assertIsNone(a.game_status()["now"]["temperature"])
        del now["temperature"]
        state["supports"], state["plugin"] = [], "0.7.3"
        write_json_atomic(os.path.join(self.bridge, "state.json"), state)
        st = a.game_status()
        self.assertNotIn("temperature", st["now"])
        self.assertNotIn("trigger:temperature_change", st["supports"])

    def test_the_game_reads_ten_thousand(self):
        import studio as studio_mod
        self.assertEqual((studio_mod.GAME_MAX_CONVERSATIONS, studio_mod.GAME_MAX_ROTATIONS, convs.MAX_MEMBERS), (10000, 10000, 10000))


# ---------------------------------------------------------------------------------------------- scripts
class Scripts(Base):
    def cli(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cdb.main(["--data", self.data, "--db", self.db] + list(args))
        return code, out.getvalue()

    def test_banter_rotation_of_lines_and_packs(self):
        st = banter.Studio(self.data, db=self.db)
        try:
            st.create_pack("Road")
            line = st.app.recordings.store.add(wav(), "d.wav", speaker="Damian", caption="Dust.", pack="road")
            remark = banter.Conversation("Remark", pack="road").say("Kliff", "Hello there.")
            road = (banter.Rotation("Road").every(5, 9).add(remark).add_line("Oongka", "Where to?")
                    .add_my_line("Dust.").add_pack("Road"))
            rep = st.save(remark, road)
            self.assertEqual(rep["rotationsAdded"], [road.id])
            r = st.rotation("Road")
            self.assertEqual([m["type"] for m in r["members"]], ["conversation", "line", "line", "pack"])
            self.assertEqual(r["members"][2], {"type": "line", "lineKey": line["lineKey"], "custom": True})
            self.assertEqual(r["pack"], "my_lines")
            # running the script again changes nothing; a member added elsewhere stays
            st.store.set_members(road.id, add=[{"type": "line", "speaker": "Damian", "voice": "unique_damian",
                                                "lineKey": "aidialogstringinfo_threat_00007"}])
            rep = st.save(remark, banter.Rotation("Road").every(5, 9).add(remark))
            self.assertEqual(len(st.rotation("Road")["members"]), 5)
            # in_rotation puts a conversation in; a new rotation goes into the pack of its conversations
            trail = banter.Rotation("Trail")
            st.save(banter.Conversation("T1", pack="road").say("Kliff", "Hello there.").in_rotation(trail))
            self.assertEqual((st.rotation("Trail")["pack"], len(st.rotation("Trail")["members"])), ("road", 1))
            self.assertEqual(st.get("T1")["trigger"], {"kind": "manual"})
            # packs from scripts
            self.assertEqual([p["id"] for p in st.packs()], ["my_lines", "road"])
            path = os.path.join(self.tmp.name, "road.zip")
            st.export_pack("Road", path)
            self.assertEqual(st.import_pack(path)["needsChoice"], True)
            self.assertTrue(st.import_pack(path, mode="keep")["imported"])
            self.assertEqual(st.validate_pack(path), {})
            st.switch_pack("road", False)
            self.assertIn("lines", [d["tier"] for d in st.lines("dust", tier="all")] and ["lines"])
            self.assertEqual([d["tier"] for d in st.lines("dust", tier="yours")], ["yours", "yours"])
        finally:
            st.db.close()
            st.catalog.close()

    def test_cdb_packs_and_rotation_members(self):
        st = banter.Studio(self.data, db=self.db)
        st.create_pack("Road")
        st.app.recordings.store.add(wav(), "d.wav", speaker="Damian", caption="Dust.", pack="road")
        st.save(banter.Conversation("Remark", pack="road").say("Kliff", "Hello there."), banter.Rotation("Road"))
        st.db.close()
        st.catalog.close()
        code, out = self.cli("packs")
        self.assertEqual(code, 0, out)
        self.assertIn("road", out)
        self.assertIn("1 lines", out)
        code, out = self.cli("rotation-add", "Road", "--conversation", "Remark", "--line", "Oongka", "Where to?",
                             "--my-line", "Dust.", "--pack", "Road")
        self.assertEqual(code, 0, out)
        self.assertIn("now has 4 members", out)
        code, out = self.cli("show", "Road")
        self.assertIn("pack road (everything in it)", out)
        self.assertIn("recorded line", out)
        code, out = self.cli("list")
        self.assertIn("in Road", out)
        code, out = self.cli("rotation-remove", "Road", "--pack", "road")
        self.assertIn("now has 3 members", out)
        code, out = self.cli("pack-off", "road")
        self.assertIn("is now off", out)
        zp = os.path.join(self.tmp.name, "road.zip")
        code, out = self.cli("export", "road", "-o", zp)
        self.assertEqual(code, 0, out)
        self.assertIn("1 lines", out)
        code, out = self.cli("validate", zp)
        self.assertEqual((code, "No mistakes found." in out), (0, True), out)
        code, out = self.cli("import", zp)
        self.assertEqual(code, 1)
        self.assertIn("--keep-both", out)
        code, out = self.cli("import", zp, "--keep-both", "--no-publish")
        self.assertEqual(code, 0, out)
        self.assertIn("Added the pack", out)
        self.assertIn("got new ids", out)
        code, out = self.cli("lines", "dust", "--tier", "yours")
        self.assertIn("[Yours]", out)
        with open(os.path.join(self.tmp.name, "broken.zip"), "wb") as f:
            f.write(b"no")
        code, out = self.cli("validate", os.path.join(self.tmp.name, "broken.zip"))
        self.assertEqual(code, 1)
        self.assertIn("not a pack", out)


if __name__ == "__main__":
    unittest.main()
