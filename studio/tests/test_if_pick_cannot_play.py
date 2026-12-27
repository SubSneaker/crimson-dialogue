"""Web tool 0.8.2 (CONTRACT.md 6m): what a rotation does when the backup it lands on cannot play. Each rotation says
"ifPickCannotPlay": "another" (pick another one right away: the default, also when the field is missing, as every
rotation did before) or "wait" (play nothing until its next moment; plugin 0.9.1). Checked here: the check and its
default, a rotation saved before the field, the game's file (written only for "wait", so the file of every other rotation
and an older plugin stay as before), the round trip through the page's API, saving and loading, a whole pack's .zip, the
older pack file and the scripts (banter.py, cdb.py). Temporary folders only."""
import contextlib
import io
import json
import os
import unittest

import banter
import cdb
import convs
import settings as settings_mod
from convs import ValidationError, clean_rotation, rotation_for_plugin
from test_packs import Base, HELLO, ROAD, WHERE

STUDIO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = convs.load_spec(os.path.join(STUDIO, "triggers.json"))
ROT = dict(ROAD, id="r_road", enabled=True)


class Check(unittest.TestCase):
    def test_default_when_missing(self):
        for missing in ({}, {"ifPickCannotPlay": None}, {"ifPickCannotPlay": ""}):
            with self.subTest(missing=missing):
                self.assertEqual(clean_rotation(dict(ROT, **missing), SPEC)["ifPickCannotPlay"], "another")
        self.assertEqual(clean_rotation({"id": "r_x"}, SPEC)["ifPickCannotPlay"], "another")

    def test_both_values_kept(self):
        for v in ("another", "wait"):
            self.assertEqual(clean_rotation(dict(ROT, ifPickCannotPlay=v), SPEC)["ifPickCannotPlay"], v)

    def test_unknown_value_is_a_mistake_in_plain_words(self):
        for bad in ("skip", "Wait", 1, True, ["wait"]):
            with self.subTest(bad=bad):
                with self.assertRaises(ValidationError) as cm:
                    clean_rotation(dict(ROT, ifPickCannotPlay=bad), SPEC)
                msg = cm.exception.errors["ifPickCannotPlay"]
                self.assertIn("pick another one right away", msg)
                self.assertIn("play nothing until the next time", msg)
                self.assertEqual(list(cm.exception.errors), ["ifPickCannotPlay"])

    def test_for_the_game_only_when_wait(self):
        # the default is not written: a rotation's shape for the game stays exactly as before
        self.assertEqual(rotation_for_plugin(clean_rotation(ROT, SPEC)), ROT)
        self.assertEqual(rotation_for_plugin(clean_rotation(dict(ROT, ifPickCannotPlay="another"), SPEC)), ROT)
        self.assertEqual(rotation_for_plugin(clean_rotation(dict(ROT, ifPickCannotPlay="wait"), SPEC)),
                         dict(ROT, ifPickCannotPlay="wait"))


class Saved(Base):
    """Through the store, the page's API, the game's file, a whole pack's .zip and the older pack file."""

    def rotation_in_file(self, app, rid):
        for r in app.store.rotations():
            if r["id"] == rid:
                return r
        return None

    def rotations_for_game(self):
        return {r["id"]: r for r in self.game_file().get("rotations") or []}

    def test_api_round_trip_and_game_file(self):
        a = self.app()
        c = a.store.create({"name": "Road talk", "steps": [HELLO, WHERE]})
        r = a.route("POST", "/api/rotations", {}, dict(ROAD, members=[{"type": "conversation", "id": c["id"]}]))["item"]
        self.assertEqual(r["ifPickCannotPlay"], "another")
        p = a.publish(force=True)
        self.assertTrue(p["ok"], p)
        self.assertNotIn("ifPickCannotPlay", self.rotations_for_game()[r["id"]])
        # the page sends its whole copy of the rule with the new choice
        d = a.route("PUT", f"/api/rotations/{r['id']}", {}, dict(r, ifPickCannotPlay="wait"))
        self.assertEqual(d["item"]["ifPickCannotPlay"], "wait")
        self.assertEqual(d["item"]["members"], [{"type": "conversation", "id": c["id"]}])   # members untouched
        a.publish(force=True)
        self.assertEqual(self.rotations_for_game()[r["id"]]["ifPickCannotPlay"], "wait")
        # its members are written as before (6m changes nothing on them)
        g = [x for x in self.game_file()["conversations"] if x.get("rotation") == r["id"]]
        self.assertEqual([(x["trigger"], x["chancePercent"]) for x in g], [({"kind": "rotation"}, 100)])
        # kept when the studio is opened again (saved in the pack's file)
        b = self.app()
        self.assertEqual(self.rotation_in_file(b, r["id"])["ifPickCannotPlay"], "wait")
        with open(os.path.join(self.data, "packs", r["pack"], "pack.json"), encoding="utf-8") as f:
            on_disk = next(x for x in json.load(f)["rotations"] if x["id"] == r["id"])
        self.assertEqual(on_disk["ifPickCannotPlay"], "wait")
        # an unknown value is refused and nothing changes
        with self.assertRaises(ValidationError) as cm:
            b.route("PUT", f"/api/rotations/{r['id']}", {}, dict(r, ifPickCannotPlay="later"))
        self.assertIn("ifPickCannotPlay", cm.exception.errors)
        self.assertEqual(self.rotation_in_file(b, r["id"])["ifPickCannotPlay"], "wait")
        self.assertIn("ifPickCannotPlay", b.route("POST", "/api/rotations/check", {}, dict(ROAD, ifPickCannotPlay="x"))["errors"])
        self.assertEqual(b.route("POST", "/api/rotations/check", {}, dict(ROAD, ifPickCannotPlay="wait"))["errors"], {})
        # and back to the default: not written for the game again
        b.route("PUT", f"/api/rotations/{r['id']}", {}, dict(r, ifPickCannotPlay="another"))
        b.publish(force=True)
        self.assertNotIn("ifPickCannotPlay", self.rotations_for_game()[r["id"]])

    def test_a_rotation_saved_before_the_field(self):
        """A pack file written by web tool 0.8.1 has no field: it picks another, and its game file is unchanged."""
        a = self.app()
        c = a.store.create({"name": "Road talk", "steps": [HELLO]})
        r = a.store.create_rotation(ROAD, members=[c["id"]])
        a.publish(force=True)
        before = self.rotations_for_game()[r["id"]]
        # take the field out of the file, as an older web tool wrote it
        path = os.path.join(self.data, "packs", r["pack"], "pack.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        for x in data["rotations"]:
            x.pop("ifPickCannotPlay", None)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        b = self.app()
        self.assertNotIn("ifPickCannotPlay", self.rotation_in_file(b, r["id"]))
        self.assertTrue(b.publish(force=True)["ok"])
        self.assertEqual(self.rotations_for_game()[r["id"]], before)
        self.assertNotIn("ifPickCannotPlay", before)
        # the page's API gives the rule with the default once it is changed; the pack's .zip checks it fine
        d = b.route("PUT", f"/api/rotations/{r['id']}", {}, {k: v for k, v in r.items() if k != "ifPickCannotPlay"})
        self.assertEqual(d["item"]["ifPickCannotPlay"], "another")

    def test_whole_pack_zip_round_trip(self):
        a = self.app()
        pid = a.library.create_pack("Road chatter")["id"]
        c = a.store.create({"name": "Road talk", "pack": pid, "steps": [HELLO]})
        r = a.store.create_rotation(dict(ROAD, pack=pid, ifPickCannotPlay="wait"), members=[c["id"]])
        r2 = a.store.create_rotation(dict(ROAD, name="Other", pack=pid), members=[c["id"]])
        _name, data = a.library.export_zip(pid)
        other = os.path.join(self.tmp.name, "other")
        settings_mod.save(other, dict(settings_mod.load(self.data), bridgeDir=os.path.join(self.tmp.name, "b2", "CDBanter")))
        b = self.app(other)
        rep = b.import_pack(data)
        self.assertTrue(rep["imported"], rep)
        self.assertEqual(self.rotation_in_file(b, r["id"])["ifPickCannotPlay"], "wait")
        self.assertEqual(self.rotation_in_file(b, r2["id"])["ifPickCannotPlay"], "another")
        # a .zip with a value no web tool knows is refused, in words
        import zipfile
        z = zipfile.ZipFile(io.BytesIO(data))
        meta = json.loads(z.read(f"{pid}/pack.json"))
        meta["rotations"][0]["ifPickCannotPlay"] = "sometimes"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as out:
            for zi in z.infolist():
                out.writestr(zi, json.dumps(meta) if zi.filename == f"{pid}/pack.json" else z.read(zi))
        third = os.path.join(self.tmp.name, "third")
        settings_mod.save(third, dict(settings_mod.load(self.data), bridgeDir=os.path.join(self.tmp.name, "b3", "CDBanter")))
        cc = self.app(third)
        with self.assertRaises(Exception) as cm:
            cc.import_pack(buf.getvalue())
        self.assertIn("play nothing until the next time", str(cm.exception))

    def test_older_pack_file_round_trip(self):
        """The older dialogues file (App.pack, cdb.py export / import): the rotation keeps "wait"; a change of only this
        choice counts as a change when it comes in again."""
        a = self.app()
        pid = a.library.create_pack("Road chatter")["id"]
        c = a.store.create({"name": "Road talk", "pack": pid, "steps": [HELLO]})
        r = a.store.create_rotation(dict(ROAD, pack=pid, ifPickCannotPlay="wait"), members=[c["id"]])
        f = a.pack(pid)
        self.assertEqual(f["rotations"][0]["ifPickCannotPlay"], "wait")
        other = os.path.join(self.tmp.name, "other")
        settings_mod.save(other, dict(settings_mod.load(self.data), bridgeDir=os.path.join(self.tmp.name, "b2", "CDBanter")))
        b = self.app(other)
        rep = b.store.import_many(f["conversations"], rotations=f["rotations"])
        self.assertEqual(rep["rotationsAdded"], [r["id"]])
        self.assertEqual(self.rotation_in_file(b, r["id"])["ifPickCannotPlay"], "wait")
        # the same file again: nothing changed; then only the choice back to "another": changed
        self.assertEqual(b.store.import_many(f["conversations"], rotations=f["rotations"])["rotationsChanged"], [])
        f["rotations"][0]["ifPickCannotPlay"] = "another"
        self.assertEqual(b.store.import_many(f["conversations"], rotations=f["rotations"])["rotationsChanged"], [r["id"]])
        self.assertEqual(self.rotation_in_file(b, r["id"])["ifPickCannotPlay"], "another")


class Scripts(Base):
    def studio(self):
        st = banter.Studio(self.data, db=self.db)
        self.apps.append(st.app)
        return st

    def test_banter_rotation(self):
        st = self.studio()
        talk = banter.Dialogue("Road 1").say("Kliff", "Hello there.")
        road = banter.Rotation("Road chatter").every(8, 15).in_order().if_pick_cannot_play("wait")
        talk.in_rotation(road)
        rep = st.save(talk, road)
        self.assertEqual(rep["rotationsAdded"], [road.id])
        self.assertEqual(st.rotation("Road chatter")["ifPickCannotPlay"], "wait")
        self.assertEqual({r["id"]: r for r in self.game_file()["rotations"]}[road.id]["ifPickCannotPlay"], "wait")
        # the default, and a value it does not know
        self.assertEqual(banter.Rotation("Other").build(st)["ifPickCannotPlay"], "another")
        with self.assertRaises(ValueError) as cm:
            banter.Rotation("Other").if_pick_cannot_play("sometimes")
        self.assertIn('"wait"', str(cm.exception))
        # the command line lists it and shows it
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cdb.main(["--data", self.data, "--db", self.db, "rotations"])
        self.assertIn("Road chatter  (if the one it lands on can't play: nothing until the next time)", out.getvalue())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cdb.main(["--data", self.data, "--db", self.db, "show", "Road chatter"])
        self.assertIn('"ifPickCannotPlay": "wait"', out.getvalue())
        # running the script again with the default puts it back (a script owns the rule, like its order)
        road2 = banter.Rotation("Road chatter").every(8, 15).in_order()
        st.save(road2)
        self.assertEqual(st.rotation("Road chatter")["ifPickCannotPlay"], "another")


if __name__ == "__main__":
    unittest.main()
