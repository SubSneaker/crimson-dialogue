r"""Crimson Dialogue from the command line: manage dialogues without the web page.

    python cdb.py list [--pack P] [--trigger KIND]       every dialogue, one per line
    python cdb.py show <id or name>                       one dialogue in full (as the game gets it)
    python cdb.py packs                                   every pack: the Original Pack's and yours, on or off, what is in it
    python cdb.py pack-on <pack> / pack-off <pack>        switch a whole pack on or off for the game
    python cdb.py export <pack> [-o file.zip]             the whole pack with its sound files, to share (pack format)
    python cdb.py export [<pack>] -o file.json            the older dialogues file (no sound files)
    python cdb.py validate <pack.zip | folder | file.json>   check a pack without saving anything
    python cdb.py import <pack.zip | folder> [--replace | --keep-both] [--dry-run]   add a pack
    python cdb.py import <file.json> [--dry-run]          add / update dialogues by id, say what changed
    python cdb.py find <quest|mission|knowledge|region> <words>   look names up in the game catalogue
    python cdb.py lines <words> [--speaker Kliff] [--tier game,cdbanter,yours]   search lines (the game's; with
                                                          --tier also the recorded lines of the packs)
    python cdb.py areas                                   every drawn area: id, shape, size, who uses it
    python cdb.py area-add "Market" --circle X Z R        add (or update, by name) a drawn area: a circle ...
    python cdb.py area-add "Bend" --corners "300,0 340,0 340,40" [--heights 10 30]   ... or a shape by its corners
    python cdb.py rotations                               every rotation: what it does, how many take turns in it
    python cdb.py rotation-add <rotation> [--dialogue D] [--line SPEAKER WORDS] [--my-line L] [--pack P]
                                                          put dialogues, lines or whole packs into a rotation
                                                          (each option may be given several times; --conversation
                                                          is the older name of --dialogue and still works)
    python cdb.py rotation-remove <rotation> [the same options]   take them out again
    python cdb.py publish                                 save conversations.json for the game now
    python cdb.py kinds                                   the words scripts use: kinds of start, conditions, the
                                                          weather kinds, the parts of the day and the stages of
                                                          the body temperature
    python cdb.py build-catalog                           (re)build the game catalogue

Options for every command: --data <folder> (default: the studio's data folder), --db, --catalog.
Exit code 0 = fine, 1 = something to fix (the reasons are printed), 2 = wrong use.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import banter  # noqa: E402
from catalog import NoCatalog  # noqa: E402
from convs import (ReadOnlyError, ValidationError, area_for_plugin, clean, clean_area, clean_rotation,  # noqa: E402
                   count_lines, rotation_for_plugin)
from linesdb import NoDatabase  # noqa: E402


def _print_errors(errors, indent="  "):
    for k, v in errors.items():
        if isinstance(v, dict):
            print(f"{indent}{k}:")
            _print_errors(v, indent + "  ")
        else:
            print(f"{indent}{k}: {v}")


def _report(rep):
    for what, label in (("areasAdded", "Areas added"), ("areasChanged", "Areas changed"),
                        ("rotationsAdded", "Rotations added"), ("rotationsChanged", "Rotations changed")):
        if rep.get(what):
            print(f"{label}: {len(rep[what])}  ({', '.join(rep[what])})")
    for what, label in (("added", "Added"), ("changed", "Changed"), ("unchanged", "Unchanged")):
        ids = rep.get(what) or []
        print(f"{label}: {len(ids)}" + (f"  ({', '.join(ids[:20])}{' …' if len(ids) > 20 else ''})" if ids else ""))
    if rep.get("dryRun"):
        print("Dry run: nothing was saved.")
    if rep.get("publish"):
        print("Game:", rep["publish"]["message"])


def _member_label(m, names):
    if m["type"] == "conversation":
        return f"dialogue {names.get(m['id'], m['id'])}"
    if m["type"] == "pack":
        return f"pack {m['id']} (everything in it)"
    if m.get("custom"):
        return f"recorded line {m['lineKey']}"
    return f"line {m['lineKey']} ({m['speaker']})"


def _members_from(st, a):
    out = []
    for c in a.conversation or []:
        out.append({"type": "conversation", "id": st.get(c)["id"]})
    for sp, words in a.line or []:
        d = st.line(sp, words)
        out.append({"type": "line", "speaker": banter.speaker_name(sp), "voice": d["voice"], "lineKey": d["key"]})
    for x in a.my_line or []:
        out.append({"type": "line", "lineKey": st.my_line(x)["lineKey"], "custom": True})
    for x in a.pack or []:
        out.append({"type": "pack", "id": st.pack(x)["id"]})
    return out


def _is_pack_file(path):
    return os.path.isdir(path) or path.lower().endswith(".zip")


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="cdb", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", default=os.path.join(HERE, "data"))
    ap.add_argument("--db")
    ap.add_argument("--catalog")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("list")
    p.add_argument("--pack")
    p.add_argument("--trigger")
    p = sub.add_parser("show")
    p.add_argument("which")
    p = sub.add_parser("validate")
    p.add_argument("file")
    p = sub.add_parser("import")
    p.add_argument("file")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--no-publish", action="store_true")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--replace", action="store_true", help="a pack with the same id is replaced")
    g.add_argument("--keep-both", action="store_true", help="a pack with the same id stays; the new one gets another id")
    p = sub.add_parser("export")
    p.add_argument("pack", nargs="?")
    p.add_argument("-o", "--out")
    sub.add_parser("packs")
    for n in ("pack-on", "pack-off"):
        p = sub.add_parser(n)
        p.add_argument("pack")
    for n in ("rotation-add", "rotation-remove"):
        p = sub.add_parser(n)
        p.add_argument("rotation")
        p.add_argument("--dialogue", "--conversation", dest="conversation", action="append", metavar="DIALOGUE",
                       help="a dialogue, by its id or name (--conversation is the older name and still works)")
        p.add_argument("--line", nargs=2, action="append", metavar=("SPEAKER", "WORDS"))
        p.add_argument("--my-line", action="append")
        p.add_argument("--pack", action="append")
    p = sub.add_parser("find")
    p.add_argument("kind", choices=["quest", "mission", "knowledge", "region", "memory", "boss", "scene", "cutscene"])
    p.add_argument("words", nargs="*")
    p.add_argument("--limit", type=int, default=20)
    p = sub.add_parser("lines")
    p.add_argument("words", nargs="*")
    p.add_argument("--speaker")
    p.add_argument("--tier", help="game, cdbanter, yours (several with commas) or all")
    p.add_argument("--limit", type=int, default=20)
    sub.add_parser("areas")
    p = sub.add_parser("area-add")
    p.add_argument("name")
    p.add_argument("--circle", nargs=3, type=float, metavar=("X", "Z", "RADIUS"))
    p.add_argument("--corners", help='"x,z x,z x,z ..." in the game ground coordinates (metres)')
    p.add_argument("--heights", nargs=2, type=float, metavar=("LOWEST", "HIGHEST"))
    sub.add_parser("rotations")
    sub.add_parser("publish")
    sub.add_parser("kinds")
    sub.add_parser("build-catalog")
    a = ap.parse_args(argv)

    if a.cmd == "build-catalog":
        import build_catalog
        return build_catalog.main(["--data", a.data])
    if a.cmd == "kinds":
        spec = banter._SPEC
        print("Kinds of start (trigger 'kind', what it is, its fields):")
        for t in spec["triggers"]:
            fields = ", ".join(f["name"] for f in t.get("fields", []))
            print(f"  {t['kind']:<18} {t['label']}" + (f"  [{fields}]" if fields else ""))
        print("Conditions ('when' fields):")
        for c in spec["conditions"]:
            print(f"  {c['name']:<18} {c['label']}")
        print("Weather (key, name, meaning), for weather_change, weatherIs and weatherIsNot:")
        for o in spec["weatherKinds"]:
            print(f"  {o['value']:<8} {o['label']:<7} {o['means']}")
        print("Parts of the day (key, on the game's clock), for day_phase and dayPhaseIs:")
        for o in spec["dayPhases"]:
            print(f"  {o['value']:<8} {o['from']} to {o['to']}")
        print('A time window (timeBetween) is {"from": "19:00", "to": "05:00"}: the start is included, the end not; an end '
              'earlier than the start goes on past midnight.')
        print("Body temperature of the character being played (key, name, the game's name, meaning), for "
              "temperature_change, temperatureIs and temperatureIsNot:")
        for o in spec["temperatureStages"]:
            print(f"  {o['value']:<12} {o['label']:<13} {o['game']:<13} {o['means']}")
        return 0
    st = banter.Studio(a.data, db=a.db, catalog=a.catalog)
    try:
        if a.cmd == "list":
            cs = st.dialogues(a.pack, a.trigger)
            rnames = {r["id"]: r["name"] for r in st.rotations()}
            through = st.store.usage()["playsThrough"]
            for c in cs:
                extra = c.get("extraTriggers") or []
                start = c["trigger"]["kind"] + (f" (+{len(extra)})" if extra else "")
                if through.get(c["id"]):       # plays only through its rotation(s)
                    start = "in " + ", ".join(rnames.get(r, "?") for r in through[c["id"]])[:14]
                print(f"{c['id']:<14} {'on ' if c['enabled'] else 'off'} {c.get('pack', 'main'):<10} "
                      f"{start:<17} {count_lines(c['steps']):>3} lines  {c['name']}")
            print(f"{len(cs)} dialogue{'s' if len(cs) != 1 else ''}")
        elif a.cmd == "show" and not any(c["id"] == a.which or c["name"].lower() == a.which.lower()
                                         for c in st.dialogues()):
            try:
                print(json.dumps(area_for_plugin(clean_area(st.area(a.which))), ensure_ascii=False, indent=1))
            except LookupError:
                r = st.rotation(a.which)  # says "No rotation with ..." when it is none of the three
                print(json.dumps(rotation_for_plugin(clean_rotation(r, st.app.spec)), ensure_ascii=False, indent=1))
                members = r.get("members") or []
                convs_in = st.store.usage()["rotations"].get(r["id"], [])
                print(f"{len(convs_in)} dialogue{'s' if len(convs_in) != 1 else ''} take turns in it: " + ", ".join(convs_in))
                names = {c["id"]: c["name"] for c in st.dialogues()}
                print(f"{len(members)} member{'s' if len(members) != 1 else ''}, in order:")
                for i, m in enumerate(members):
                    print(f"  {i + 1:>3}. {_member_label(m, names)}")
        elif a.cmd == "show":
            c = st.get(a.which)
            print(json.dumps(st.app.for_game(c), ensure_ascii=False, indent=1))
            for w in st.check(c)[1]:
                print("Warning:", w["message"])
        elif a.cmd == "packs":
            for p in st.packs():
                c = p["counts"]
                print(f"{p['id']:<18} {'on ' if p['on'] else 'off'} {p['tier']:<9} {c['lines']:>4} lines "
                      f"{c['conversations']:>4} dialogues {c['rotations']:>3} rotations {c['areas']:>3} areas  "
                      f"{p['name']}{'  (read only)' if p['readOnly'] else ''}")
            print(f"{len(st.packs())} packs")
        elif a.cmd in ("pack-on", "pack-off"):
            r = st.switch_pack(a.pack, a.cmd == "pack-on")
            print(f"{st.pack(a.pack)['name']} is now {'on' if a.cmd == 'pack-on' else 'off'}.")
            print("Game:", r["message"])
        elif a.cmd in ("rotation-add", "rotation-remove"):
            r = st.rotation(a.rotation)
            members = _members_from(st, a)
            if not members:
                print("Say what to put in or take out: --dialogue, --line SPEAKER WORDS, --my-line or --pack.")
                return 2
            if a.cmd == "rotation-add":
                r = st.store.set_members(r["id"], add=members)
            else:
                r = st.store.set_members(r["id"], remove=members)
            print(f"{r['name']} now has {len(r['members'])} member{'s' if len(r['members']) != 1 else ''}.")
            print("Game:", st.app.publish()["message"])
        elif a.cmd == "validate" and _is_pack_file(a.file):
            res = st.validate_pack(a.file)
            bad = bool(res.get("pack", {}).get("errors"))
            for k, v in (res.get("pack", {}).get("errors") or {}).items():
                print("  needs fixing -", v)
            for w in res.get("pack", {}).get("warnings") or []:
                print("  warning -", w)
            print("No mistakes found." if not bad else "This pack cannot be added (see above).")
            return 1 if bad else 0
        elif a.cmd == "validate":
            res = st.validate_pack(a.file)
            bad = False
            for name, r in res.items():
                print(name)
                if r["errors"]:
                    bad = True
                    _print_errors(r["errors"], "  needs fixing - ")
                for w in r["warnings"]:
                    print("  warning -", w)
            print("No mistakes found." if not bad else "Some dialogues need fixing (see above).")
            return 1 if bad else 0
        elif a.cmd == "import" and _is_pack_file(a.file):
            mode = "replace" if a.replace else "keep" if a.keep_both else None
            try:
                rep = st.import_pack(a.file, dry_run=a.dry_run, publish=not a.no_publish, mode=mode)
            except banter.PackError as ex:
                print(ex)
                return 1
            p = rep["pack"]
            if rep["needsChoice"]:
                print(f"There is already a pack with the id {p['id']} (“{rep['existing']['name']}”). Nothing was added. "
                      "Run again with --replace (the old one goes) or --keep-both (the new one gets another id).")
                return 1
            for w in rep["warnings"]:
                print("Warning:", w)
            for kind, ren in rep["renamed"].items():
                print(f"{len(ren)} {'dialogues' if kind == 'conversations' else kind} got new ids, because other "
                      "packs already use theirs.")
            c = p["counts"]
            what = f"{c['lines']} lines, {c['conversations']} dialogues, {c['rotations']} rotations, {c['areas']} areas"
            if a.dry_run:
                print(f"Dry run: the pack “{p['name']}” ({what}) can be added. Nothing was saved.")
            else:
                print(f"Added the pack “{p['name']}” (id {p['id']}): {what}.")
                if c["lines"]:
                    print("Its recorded lines reach the game after the install on the Recordings tab (game closed).")
            if rep.get("publish"):
                print("Game:", rep["publish"]["message"])
        elif a.cmd == "import":
            _report(st.import_pack(a.file, dry_run=a.dry_run, publish=not a.no_publish))
        elif a.cmd == "export" and a.pack and not (a.out or "").lower().endswith(".json"):
            out = a.out or f"{st.pack(a.pack)['id']}.zip"
            st.export_pack(a.pack, out)
            p = st.pack(a.pack)
            print(f"Wrote the pack “{p['name']}” ({p['counts']['lines']} lines, {p['counts']['conversations']} "
                  f"dialogues) to {out}")
        elif a.cmd == "export":
            data = st.export_pack(a.pack)
            text = json.dumps(data, ensure_ascii=False, indent=1)
            if a.out:
                with open(a.out, "w", encoding="utf-8", newline="\n") as f:
                    f.write(text)
                print(f"Wrote {len(data['conversations'])} dialogues to {a.out}")
            else:
                print(text)
        elif a.cmd == "find":
            res = st.catalog.search(a.kind, " ".join(a.words), limit=a.limit)
            for it in res["items"]:
                print(f"{it['key']:>11}  {it['label']}" + (f"   ({it['detail']})" if it.get("detail") else ""))
                if a.kind == "boss" and len(it.get("fights") or []) > 1:     # the fights to pick from: (boss, fight) in scripts
                    print(" " * 13 + "fights: " + ", ".join(f"{f['value']} ({f['label']})" for f in it["fights"]))
            print(f"{res['total']} found" + (f", {len(res['items'])} shown" if res["total"] > len(res["items"]) else ""))
        elif a.cmd == "lines":
            items = st.lines(" ".join(a.words), a.speaker, limit=a.limit, tier=a.tier)
            for d in items:
                mark = f"[{d.get('tierName', 'Game')}] " if a.tier else ""
                print(f"{mark}{d['speaker'][:18]:<18} {d['key']:<52} {d['text'][:90]}")
            print(f"{len(items)} shown")
        elif a.cmd == "areas":
            use = st.store.usage()["areas"]
            for ar in st.areas():
                size = f"circle r={ar['radius']} m" if ar["shape"] == "circle" else f"{len(ar['points'])} corners"
                users = ", ".join(u["name"] or u["id"] for u in use.get(ar["id"], [])) or "not used"
                print(f"{ar['id']:<14} {size:<18} {ar['name']}   ({users})")
            print(f"{len(st.areas())} drawn areas")
        elif a.cmd == "area-add":
            if bool(a.circle) == bool(a.corners):
                print("Give either --circle X Z RADIUS or --corners \"x,z x,z x,z ...\".")
                return 2
            corners = None
            if a.corners:
                corners = [tuple(float(v) for v in pair.split(",")) for pair in a.corners.replace(";", " ").split()]
            try:
                old = st.area(a.name)["id"]
            except LookupError:
                old = None
            area = banter.Area(a.name, circle=tuple(a.circle) if a.circle else None, corners=corners,
                               heights=tuple(a.heights) if a.heights else None, id=old)
            _report(st.save(area))
            print("Area id:", area.id)
        elif a.cmd == "rotations":
            for r in st.rotations():
                t = r["trigger"]
                when = (f"every {t['minMinutes']}-{t['maxMinutes']} min" if t["kind"] == "interval"
                        else "weather: " + ("/".join(t.get("weather") or []) or "any change") if t["kind"] == "weather_change"
                        else "begins: " + ("/".join(t.get("phases") or []) or "every part") if t["kind"] == "day_phase"
                        else "temperature: " + ("/".join(t.get("temperature") or []) or "any change")
                        if t["kind"] == "temperature_change"
                        else "after a Visione memory" + (f" ({len(t.get('memories') or [])} picked)" if t.get("memories") else "")
                        + (", to the end" if t.get("toTheEnd") else "") if t["kind"] == "visione_memory"
                        else "after a cutscene" + (f" ({len(t.get('cutscenes') or [])} picked)" if t.get("cutscenes") else "")
                        if t["kind"] == "cutscene_ended"
                        else f"during a cutscene, {t.get('seconds') or 0:g} s after " + (t.get("after") or "it begins") if t["kind"] == "in_cutscene"
                        else f"after a boss ({len(t.get('bosses') or [])} picked)" if t["kind"] == "boss_defeated"
                        else t["kind"])
                print(f"{r['id']:<14} {'on ' if r.get('enabled', True) else 'off'} {when:<18} {r.get('order', 'shuffle'):<9} "
                      f"{len(r.get('members') or []):>3} in it  {r['name']}"
                      + ("  (if the one it lands on can't play: nothing until the next time)"
                         if r.get("ifPickCannotPlay") == "wait" else ""))
            print(f"{len(st.rotations())} rotations")
        elif a.cmd == "publish":
            r = st.publish()
            print(r["message"], r.get("path", ""))
            return 0 if r["ok"] else 1
    except ValidationError as ex:
        print("Not saved. Some dialogues need fixing:")
        _print_errors(ex.errors)
        return 1
    except (LookupError, NoCatalog, NoDatabase, OSError, ValueError, banter.PackError) as ex:
        print(ex)
        return 1
    except ReadOnlyError as ex:
        print(ex)
        return 1
    finally:
        st.db.close()
        st.catalog.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
