"""Web tool 0.8.0: the Packs tab's install status took about 5 s on the author's data (175 custom lines), and the tab asks after
every change, so "New pack" took 7 s to answer. Two causes, both fixed without changing any answer: finding a pack's
folder deep-copied every pack once per line (packs.Library), and every installed copy was read in full every time
(recordings_install.state_by_line_key). Temporary folders only."""
import os
import time
import unittest
from unittest import mock

import packs
import recordings_install as inst
from test_packs import Base, wav


class Lookups(Base):
    def test_lookups_agree_with_the_full_list_and_copy_nothing(self):
        a = self.app()
        road = a.library.create_pack("Road")
        a.library.create_pack("Night")
        a.library.set_on(road["id"], False)
        lib = a.library
        full = lib.packs()
        self.assertEqual(lib.ids(), [p["id"] for p in full])
        self.assertEqual(lib.on_ids(), [p["id"] for p in full if p["id"] != road["id"]])
        for p in full:
            self.assertEqual(lib.folder_for(p["id"]), p["folder"])
            self.assertEqual(lib.writable(p["id"]), lib.writable(p))
            self.assertEqual(lib.get(p["id"]), p)
            self.assertEqual(lib.facts()[p["id"]]["name"], p["name"])
        with self.assertRaises(packs.PackNotFound):
            lib.folder_for("no_such_pack")
        self.assertIsNone(lib.get("no_such_pack"))
        self.assertFalse(lib.writable("no_such_pack"))
        # what get() hands out is the caller's own copy
        g = lib.get(road["id"])
        g["name"] = "changed here only"
        g["lines"].append({"lineKey": "x"})
        self.assertEqual((lib.get(road["id"])["name"], lib.get(road["id"])["lines"]), ("Road", []))
        # finding folders, ids and on/off copies nothing
        with mock.patch.object(packs.copy, "deepcopy", side_effect=AssertionError("copied")):
            lib.folder_for(road["id"])
            lib.ids()
            lib.on_ids()
            lib.writable(road["id"])
            lib.facts()

    def test_install_status_reads_a_changed_copy_again(self):
        a = self.app()
        rec = a.recordings.store.add(wav(), "r.wav", speaker="Kliff", caption="Hm.", pack="my_lines")
        store, langs = a.recordings.store.voiced(), ["english(us)"]
        self.assertEqual(inst.state_by_line_key(store, self.mods, langs)[rec["lineKey"]], "missing")
        inst.install(store, self.mods, langs, lambda: False)
        self.assertEqual(inst.state_by_line_key(store, self.mods, langs)[rec["lineKey"]], "installed")
        self.assertEqual(inst.state_by_line_key(store, self.mods, langs)[rec["lineKey"]], "installed")   # kept answer
        # the installed copy changes (same size, other bytes, a later time): noticed
        game = store.path("game", rec)
        cur = os.path.join(inst.mod_folder(self.mods, inst.MOD_MY_LINES), "files", "sound", "windows", langs[0],
                           os.path.basename(game))
        with open(cur, "rb") as f:
            data = bytearray(f.read())
        data[-1] ^= 0xFF
        with open(cur, "wb") as f:
            f.write(bytes(data))
        st = os.stat(cur)
        os.utime(cur, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        self.assertEqual(inst.state_by_line_key(store, self.mods, langs)[rec["lineKey"]], "changed")
        os.remove(cur)
        self.assertEqual(inst.state_by_line_key(store, self.mods, langs)[rec["lineKey"]], "missing")

    def test_check_what_will_change_reads_only_changed_files_again(self):
        a = self.app()
        kept = os.path.join(self.tmp.name, "install-check.json")
        inst.remember_in(kept)
        self.addCleanup(inst.remember_in, "")
        langs = ["english(us)", "german"]
        recs = [a.recordings.store.add(wav(0.2 + i / 10), f"r{i}.wav", speaker="Kliff", caption=f"Line {i}.", pack="my_lines")
                for i in range(3)]
        store = a.recordings.store.voiced()
        inst.install(store, self.mods, langs, lambda: False)
        self.assertTrue(inst.plan(store, self.mods, langs)["nothingToDo"])
        inst.remember_in(kept)          # as after a restart of the studio
        real, read = inst._read, []
        with mock.patch.object(inst, "_read", side_effect=lambda p: (read.append(p), real(p))[1]):
            p = inst.plan(store, self.mods, langs)
        self.assertTrue(p["nothingToDo"])
        self.assertEqual((p["unchanged"], [x for x in read if x.endswith(".wem")]), (6, []))
        # one copy changed (same size), one gone: both are to be written, the rest is not read
        name = [os.path.basename(store.path("game", r)) for r in recs]
        at = lambda lang, n: os.path.join(inst.mod_folder(self.mods), "files", "sound", "windows", lang, n)
        with open(at("german", name[0]), "r+b") as f:
            f.seek(-1, 2)
            b = f.read(1)
            f.seek(-1, 2)
            f.write(bytes([b[0] ^ 0xFF]))
        st = os.stat(at("german", name[0]))
        os.utime(at("german", name[0]), ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        os.remove(at("english(us)", name[1]))
        p = inst.plan(store, self.mods, langs)
        self.assertEqual({(os.path.basename(os.path.dirname(w)), os.path.basename(w)) for w in p["write"]},
                         {("german", name[0]), ("english(us)", name[1])})
        inst.install(store, self.mods, langs, lambda: False)
        self.assertTrue(inst.plan(store, self.mods, langs)["nothingToDo"])
        # a line whose own sound file is gone is still an error
        os.remove(store.path("game", recs[2]))
        with self.assertRaises(inst.InstallError):
            inst.plan(store, self.mods, langs)
        # a broken file of kept answers only means comparing again
        with open(kept, "w") as f:
            f.write("{broken")
        inst.remember_in(kept)
        self.assertEqual(inst._SAME, {})

    def test_the_check_right_after_an_install_reads_nothing_again(self):
        # the page says "Installing…" until that check is done; with 600 lines in 8 languages it took 24 s (0.6.0)
        a = self.app()
        kept = os.path.join(self.tmp.name, "install-check.json")
        inst.remember_in(kept)
        self.addCleanup(inst.remember_in, "")
        langs = ["english(us)", "german"]
        recs = [a.recordings.store.add(wav(0.2 + i / 10), f"r{i}.wav", speaker="Kliff", caption=f"Line {i}.", pack="my_lines")
                for i in range(2)]
        store = a.recordings.store.voiced()
        inst.install(store, self.mods, langs, lambda: False)
        for restarted in (False, True):
            if restarted:
                inst.remember_in(kept)
            real, read = inst._read, []
            with mock.patch.object(inst, "_read", side_effect=lambda p: (read.append(p), real(p))[1]):
                got = inst.state_by_line_key(store, self.mods, langs)
            self.assertEqual([got[r["lineKey"]] for r in recs], ["installed"] * 2)
            self.assertEqual(read, [])
        # a copy that did not arrive whole is not taken for a good one
        name = os.path.basename(store.path("game", recs[0]))
        cur = os.path.join(inst.mod_folder(self.mods), "files", "sound", "windows", "german", name)
        with open(cur, "wb") as f:
            f.write(b"half")
        self.assertEqual(inst.state_by_line_key(store, self.mods, langs)[recs[0]["lineKey"]], "changed")

    def test_many_lines_are_quick(self):
        a = self.app()
        for i in range(60):
            a.recordings.store.add(wav(0.2), f"r{i}.wav", speaker="Kliff", caption=f"Line {i}.", pack="my_lines")
        for i in range(8):
            a.library.create_pack(f"Pack {i}")
        store = a.recordings.store.voiced()
        t = time.perf_counter()
        inst.state_by_line_key(store, self.mods, ["english(us)"])
        self.assertLess(time.perf_counter() - t, 1.5)


if __name__ == "__main__":
    unittest.main()
