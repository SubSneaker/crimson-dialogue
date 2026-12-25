"""A tiny synthetic 'game' for the tests: a few voice files in fake .paz archives, text tables,
speakers, kinds of line and line lists. Nothing here touches the real game."""
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(HERE)
sys.path.insert(0, STUDIO)
import build_index as bi  # noqa: E402
import gamefiles as gf  # noqa: E402
import packs as _packs  # noqa: E402

# Tests never read the real CDBanter mod package (..\packs next to the studio): every studio made in a test sees
# an empty folder of its own instead, unless the test names one.
import tempfile as _tempfile  # noqa: E402
MODPACKS = _tempfile.mkdtemp(prefix="cdb_test_modpacks_")
_packs.DEFAULT_MOD_DIR = MODPACKS

FAKE_VGM = os.path.join(HERE, "fake_vgm.py")


def wem(samples, rate=48000, payload=b"x" * 64):
    fmt = struct.pack("<HHIIHHHHI", 0xFFFF, 1, rate, 9000, 0, 0, 0x30, 0, 0x4101) + struct.pack("<I", samples)
    fmt += b"\0" * (66 - len(fmt))
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(payload)) + payload
    return b"RIFF" + struct.pack("<I", len(body)) + body


def rec_name(name, extra=b""):
    n = name.encode()
    return struct.pack("<I", len(n)) + n + extra


def list_rec(name, key, kind, text_keys):
    data = b"".join(struct.pack("<I", gf.hashlittle(k.encode(), gf.LINE_HASH_SEED)) + b"\x01\x00"
                    for k in text_keys)
    return rec_name(name, struct.pack("<I", key) + b"\0" * 6 + struct.pack("<I", kind) + b"\0\0" + data)


VOICES = ["Unique_Kliff", "Unique_Oongka", "Unique_Damian", "Unique_Old_Kliff", "NHM_Adult_Citizen_1", "Wolf"]
ENG = {
    "aidialog": [("aidialogstringinfo_reply_following_43210", "Where to?"),
                 ("aidialogstringinfo_hello_00001", "Hello there."),
                 ("aidialogstringinfo_threat_00007", "Back off!")],
    "questdialog": [("questdialog_quest_05158", "Fish? Oh, Anne asked you to come?")],
    "sequencer": [("splithorn_boss_0200_player_00002", "Brigands plundering a home in ruin...?")],
    "sequencer.dlc_01": [("kliffstory_1700_dlc_player_00000", "For now, it's only a field of sand.")],
    "narrationdialog": [("textdialog_recipe_00001", "A recipe, not voiced.")],
}
KOR = {"aidialog": [("aidialogstringinfo_reply_following_43210", "어디로?")],
       # the expansion's line has its subtitle in another language too (a swap copies every language, CONTRACT.md 6p)
       "sequencer.dlc_01": [("kliffstory_1700_dlc_player_00000", "지금은 그저 모래밭일 뿐이야.")]}
# (language folder, file name, samples, dlc)
FILES = [
    ("english(us)", "unique_oongka_aidialogstringinfo_reply_following_43210", 87840, False),   # 1830 ms
    ("korean", "unique_oongka_aidialogstringinfo_reply_following_43210", 90000, False),
    ("english(us)", "unique_kliff_aidialogstringinfo_hello_00001", 48000, False),
    ("english(us)", "nhm_adult_citizen_1_aidialogstringinfo_hello_00001", 24000, False),
    ("english(us)", "unique_damian_aidialogstringinfo_threat_00007", 30000, False),
    ("english(us)", "nhm_adult_citizen_1_questdialog_quest_05158", 177456, False),
    ("english(us)", "unique_old_kliff_splithorn_boss_0200_player_00002", 96000, False),
    ("english(us)", "unique_kliff_kliffstory_1700_dlc_player_00000", 120000, True),
    ("french", "unique_kliff_kliffstory_1700_dlc_player_00000", 125000, True),
    ("english(us)", "unique_kliff_cutline_9000_player_00001", 50000, False),  # no subtitle
    ("english(us)", "_circusmachine_9000_boss_00_00001", 148302, False),     # no speaker
    ("media", "1000346462", 48000, False),                                    # sound effect: skipped
]
KINDS = {1000035: "Reply_following", 1000000: "Hello"}
LISTS = [list_rec("Oongka_Reply_Following", 501, 1000035, ["aidialogstringinfo_reply_following_43210"]),
         list_rec("NHM_Hello", 502, 1000000, ["aidialogstringinfo_hello_00001"]),
         list_rec("Threat_Faction_Wolf", 503, 0, ["aidialogstringinfo_threat_00007"])]


class FakeSource(bi.GameSource):
    """Same reading code as the real game source for voice files; tables come from memory."""

    def __init__(self, game):
        super().__init__(game, log=lambda *a: None)
        self._ents = []
        paz = {}
        for folder, name, samples, dlc in FILES:
            rel = "dlc/dlc_01/0006" if dlc else "0006"
            d = os.path.join(game, *rel.split("/"))
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, "0.paz")
            data = wem(samples, payload=name.encode() * 3)
            off = paz.setdefault(p, 0)
            with open(p, "ab") as f:
                f.write(data + b"\0" * 3)
            paz[p] = off + len(data) + 3
            self._ents.append(dict(path=f"sound/windows/{folder}/{name}", ext=".wem", paz=0, offset=off,
                                   csize=len(data), usize=len(data), flags=0, group="0006", dir=d,
                                   rel=rel, dlc=dlc))
        for lang, tables in (("eng", ENG), ("kor", KOR)):
            for t, recs in tables.items():
                self._ents.append(dict(path=f"gamedata/stringtable/binary__/{lang}/{t}", ext=".paloc",
                                       dlc=t.endswith(".dlc_01"), records=[(0, k, x) for k, x in recs]))

    def entries(self):
        return list(self._ents)

    def text_records(self, e):
        return e["records"]

    def static(self, ents, name):
        if name == "dialogvoiceinfo":
            return [(i, rec_name(v, b"\0" * 8)) for i, v in enumerate(VOICES)]
        if name == "aidialogtypeinfo":
            return [(k, rec_name(n)) for k, n in KINDS.items()]
        if name == "aidialogstringinfo":
            return list(enumerate(LISTS))
        return []


def build_fake(root):
    game = os.path.join(root, "game")
    os.makedirs(game, exist_ok=True)
    db = os.path.join(root, "data", "studio.db")
    stats = bi.build(FakeSource(game), db, log=lambda *a: None)
    return game, db, stats


def reset_studio(app):
    """An empty studio between tests: no packs of yours except an empty "My lines", nothing switched off."""
    import shutil
    lib = app.library
    shutil.rmtree(lib.user_root, ignore_errors=True)
    lib._cache.clear()
    lib._save_state({"format": 1, "migrated": {"at": "test"}})
    lib.ensure_default()


def own_pack_file(data, pack="my_lines"):
    """Where a pack of yours keeps its conversations, areas, rotations and lines."""
    return os.path.join(data, "packs", pack, "pack.json")
