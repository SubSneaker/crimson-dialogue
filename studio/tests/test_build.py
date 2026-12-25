"""Index builder: file formats and joining logic on small synthetic inputs."""
import json
import os
import sqlite3
import struct
import tempfile
import unittest

import lz4.block

from fixture import FILES, bi, build_fake, gf, wem


class Formats(unittest.TestCase):
    def test_hashlittle_known_values(self):
        self.assertEqual(gf.hashlittle(b"", 0), 0xDEADBEEF)
        self.assertEqual(gf.hashlittle(b"Four score and seven years ago", 0), 0x17770551)

    def test_paloc_decode(self):
        recs = [(5, "questdialog_quest_05158", "Fish?"), (6, "k2", "Ünïcode ✓")]
        payload = b"".join(struct.pack("<QI", t, len(k)) + k.encode() + struct.pack("<I", len(x.encode())) + x.encode()
                           for t, k, x in recs) + struct.pack("<I", len(recs))
        comp = lz4.block.compress(payload, store_size=False)
        head = b"paloc\0\0\0\0" + struct.pack("<II", len(comp), len(payload))
        self.assertEqual(gf.paloc_decode(head + b"\0" * (512 - len(head)) + comp), recs)

    def test_static_table_and_line_list(self):
        from fixture import list_rec
        recs = [list_rec("Oongka_Reply", 7, 1000035, ["a_1", "b_2"]), list_rec("Other", 8, 0, ["c_3"])]
        body = b"".join(recs)
        header = struct.pack("<H", 2) + struct.pack("<II", 7, 0) + struct.pack("<II", 8, len(recs[0]))
        tab = gf.static_table(header, body)
        self.assertEqual([k for k, _ in tab], [7, 8])
        hashes = {gf.hashlittle(k.encode(), gf.LINE_HASH_SEED): k for k in ("a_1", "b_2", "c_3")}
        self.assertEqual(gf.line_list(tab[0][1], hashes), ("Oongka_Reply", 1000035, ["a_1", "b_2"]))
        self.assertEqual(gf.line_list(tab[1][1], hashes), ("Other", 0, ["c_3"]))

    def test_static_table_206_layout(self):
        """(0.7.1) game 2.06 (Steam build 26949954): the names in the header (key, name, offset, size), a record = key, a
        running number, the fields; read back in the earlier form, so every reader (here line_list) is unchanged"""
        from fixture import list_rec
        old = [list_rec("Oongka_Reply", 7, 1000035, ["a_1", "b_2"]), list_rec("Other", 8, 0, ["c_3"])]
        hashes = {gf.hashlittle(k.encode(), gf.LINE_HASH_SEED): k for k in ("a_1", "b_2", "c_3")}
        for count_fmt in ("<H", "<I"):          # the count is a u16, or a u32 in some tables (questinfo ...)
            body, header = b"", struct.pack(count_fmt, len(old))
            for n, rec in enumerate(old):
                ln = struct.unpack_from("<I", rec, 0)[0]
                name, rest = rec[4:4 + ln], rec[4 + ln:]          # rest = key (u32) + fields
                new = rest[:4] + struct.pack("<I", n) + rest[4:]
                header += rest[:4] + struct.pack("<I", ln) + name + struct.pack("<II", len(body), len(new))
                body += new
            tab = gf.static_table(header, body)
            self.assertEqual([(k, r) for k, r in tab], [(7, old[0]), (8, old[1])])
            self.assertEqual(gf.line_list(tab[0][1], hashes), ("Oongka_Reply", 1000035, ["a_1", "b_2"]))
        # a u16 key (regioninfo): the key is two bytes in both places
        rec = struct.pack("<I", 6) + b"Region" + struct.pack("<H", 12) + b"\x00\x01\x02"
        header = struct.pack("<H", 1) + struct.pack("<HI", 12, 6) + b"Region" + struct.pack("<II", 0, 2 + 4 + 3)
        body = struct.pack("<H", 12) + struct.pack("<I", 0) + b"\x00\x01\x02"
        self.assertEqual(gf.static_table(header, body), [(12, rec)])

    def test_wem_duration(self):
        self.assertEqual(gf.wem_info(wem(148302))["ms"], 3090)  # value checked against vgmstream
        self.assertIsNone(gf.wem_info(b"not a riff"))


class Helpers(unittest.TestCase):
    def test_split_file_name(self):
        voices = {"unique_kliff", "unique_old_kliff", "nhm_adult_citizen_1", "unique_witch_bari"}
        keys = {"questdialog_quest_05495", "kliffstory_1700_dlc_player_00000"}
        self.assertEqual(bi.split_file_name("unique_witch_bari_questdialog_quest_05495", voices, keys),
                         ("unique_witch_bari", "questdialog_quest_05495"))
        self.assertEqual(bi.split_file_name("unique_kliff_kliffstory_1700_dlc_player_00000", voices, keys),
                         ("unique_kliff", "kliffstory_1700_dlc_player_00000"))
        self.assertEqual(bi.split_file_name("unique_old_kliff_x_1", voices, keys), ("unique_old_kliff", "x_1"))
        self.assertEqual(bi.split_file_name("_circus_9000_00001", voices, keys), ("", "circus_9000_00001"))
        self.assertEqual(bi.split_file_name("mystery_questdialog_quest_05495", voices, keys),
                         ("mystery", "questdialog_quest_05495"))

    def test_scene_of(self):
        self.assertEqual(bi.scene_of("splithorn_boss_0200_player_00002"), "splithorn_boss_0200")
        self.assertEqual(bi.scene_of("kliffstory_1500_dlc_npc_00_00056"), "kliffstory_1500_dlc")
        self.assertEqual(bi.scene_of("questdialog_quest_05158"), "questdialog_quest")

    def test_labels(self):
        self.assertEqual(bi.speaker_info("Unique_Damian"), ("Damiane", "main"))
        self.assertEqual(bi.speaker_info("Unique_WhiteCrow"), ("White Crow", "named"))
        self.assertEqual(bi.speaker_info("NHW_Adult_Noble_4"), ("Adult noble 4 (woman)", "people"))
        self.assertEqual(bi.speaker_info("Wolf"), ("Wolf", "other"))
        self.assertEqual(bi.kind_label("Reply_following"), "Reply following")
        self.assertEqual(bi.kind_label("BattleIng"), "In battle")
        self.assertEqual(bi.kind_label("Reaction_ISee"), "Reaction I see")


class Build(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.game, cls.db, cls.stats = build_fake(cls.tmp.name)
        cls.c = sqlite3.connect(cls.db)

    @classmethod
    def tearDownClass(cls):
        cls.c.close()
        cls.tmp.cleanup()

    def q(self, sql, *a):
        return self.c.execute(sql, a).fetchall()

    def test_counts(self):
        voice_files = [f for f in FILES if f[0] != "media"]
        self.assertEqual(self.stats["voiceFiles"], len(voice_files))
        self.assertEqual(self.stats["lines"], 9)  # 10 files, the Korean copy joins its English line
        self.assertEqual(self.stats["unmatched"], 2)
        self.assertEqual(self.stats["matched"], 7)
        self.assertEqual(self.stats["filesPerLanguage"], {"en": 9, "ko": 1, "fr": 1})
        self.assertEqual(self.stats["voiceLanguages"]["fr"], "French")
        self.assertNotIn("media", json.dumps(self.stats["filesPerLanguage"]))

    def test_line_join(self):
        (row,) = self.q("SELECT speaker, text, source, category, dur_ms, langs, scene FROM lines "
                        "WHERE key='aidialogstringinfo_reply_following_43210'")
        self.assertEqual(row, ("Oongka", "Where to?", "aidialog", "Everyday remark", 1830, ",en,ko,",
                               "Oongka_Reply_Following"))
        (row,) = self.q("SELECT voice, speaker, scene, dlc, langs FROM lines WHERE key LIKE 'kliffstory%'")
        self.assertEqual(row, ("unique_kliff", "Kliff", "kliffstory_1700_dlc", 1, ",en,fr,"))
        (row,) = self.q("SELECT voice, speaker, text FROM lines WHERE key LIKE 'splithorn%'")
        self.assertEqual(row, ("unique_old_kliff", "Old Kliff", "Brigands plundering a home in ruin...?"))

    def test_kinds_and_lists(self):
        rows = self.q("SELECT l.voice, k.kind, k.list FROM line_kinds k JOIN lines l ON l.id=k.line_id ORDER BY 1")
        self.assertEqual(rows, [("nhm_adult_citizen_1", 1000000, "NHM_Hello"), ("unique_damian", 0, "Threat_Faction_Wolf"),
                                ("unique_kliff", 1000000, "NHM_Hello"), ("unique_oongka", 1000035, "Oongka_Reply_Following")])
        self.assertEqual(self.q("SELECT lines FROM kinds WHERE key=1000000"), [(2,)])

    def test_unmatched_and_no_speaker(self):
        rows = dict(self.q("SELECT key, speaker FROM lines WHERE text=''"))
        self.assertEqual(rows, {"cutline_9000_player_00001": "Kliff", "circusmachine_9000_boss_00_00001": "Unknown speaker"})

    def test_audio_location_reads_back(self):
        (lid,) = self.q("SELECT id FROM lines WHERE key LIKE 'kliffstory%'")[0]
        (d, paz, off, size) = self.q("SELECT dir, paz, offset, size FROM audio WHERE line_id=? AND lang='fr'", lid)[0]
        self.assertEqual(d, "dlc/dlc_01/0006")
        with open(os.path.join(self.game, *d.split("/"), f"{paz}.paz"), "rb") as f:
            f.seek(off)
            data = f.read(size)
        self.assertEqual(data[:4], b"RIFF")
        self.assertIn(b"unique_kliff_kliffstory", data)

    def test_other_languages_and_search(self):
        self.assertEqual(self.q("SELECT text FROM texts WHERE key='aidialogstringinfo_reply_following_43210' AND lang='kor'"),
                         [("어디로?",)])
        hits = self.q("SELECT rowid FROM lines_fts WHERE lines_fts MATCH '\"anne\"*'")
        self.assertEqual(len(hits), 1)

    def test_rebuild_replaces_database(self):
        stats = bi.build(__import__("fixture").FakeSource(self.game + "2"), self.db + "2", log=lambda *a: None)
        stats2 = bi.build(__import__("fixture").FakeSource(self.game + "3"), self.db + "2", log=lambda *a: None)
        self.assertEqual(stats["lines"], stats2["lines"])
        self.assertFalse(os.path.exists(self.db + "2.new"))


if __name__ == "__main__":
    unittest.main()
