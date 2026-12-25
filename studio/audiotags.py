"""Audio tags ([raspy], [calm], [pause] ...): short directions in square brackets that Eleven v4 and Eleven v3 follow.

What is here:
  strip_tags(text)      the words without their audio tags (what a caption shows; captions never carry tags)
  clean_caption(text)   the same, but a text without tags is left exactly as it is (its line breaks stay)
  tags_in(text)         the tags written in a text, tidied: "[ low pitch]" counts as "[low pitch]", and a tag whose
                        closing bracket was forgotten before the next one ("[calm[ low pitch]") still counts
  learn(uses, now_ms)   the owner's own tags, ranked, from what they wrote to be spoken (voice_api.py gives every take
                        and every custom line's spoken text): most used first, a recent use counting a little more,
                        and per speaker the tags used for that character first, then the others
  STARTERS              the tags offered to someone who has not written any yet (from ElevenLabs' prompting guide)

A text counts once per speaker however many takes were made of it ("Another take" is not writing it again), and a tag
counts once per text. Upper and lower case and spaces inside the brackets do not make another tag; the spelling
shown is the one written most often (the latest on a tie).
"""
import re
import time

TAG_RE = re.compile(r"\[[^\[\]\n]{1,40}\]")
LEARN_RE = re.compile(r"\[([^\[\]\n]{1,40})(?:\]|(?=\[))")
STARTERS = ["[sighs]", "[whispers]", "[laughs]", "[exhales]", "[clears throat]", "[sarcastic]", "[curious]", "[excited]",
            "[angry]", "[sad]", "[shouts]", "[crying]", "[mischievously]"]
SPEAKERS = ("Kliff", "Damian", "Oongka")
HALF_LIFE_DAYS = 14         # how fast the extra weight of a recent use fades
RECENT_BONUS = 0.5          # a use made today counts 1.5, two weeks ago 1.25, long ago 1
MAX_TAGS = 300


def strip_tags(text):
    """The words of a text without its audio tags: what the caption shows."""
    return re.sub(r"\s{2,}", " ", TAG_RE.sub("", text or "")).strip()


def clean_caption(text):
    """A caption without audio tags. A text that has none is returned exactly as it is."""
    text = text or ""
    return strip_tags(text) if TAG_RE.search(text) else text


def has_tags(text):
    return bool(TAG_RE.search(text or ""))


def tidy(inner):
    """The words inside the brackets, as shown: spaces at the ends dropped, runs of spaces made one."""
    return " ".join(str(inner or "").split())


def key_of(tag):
    """What makes two tags the same: "[ Low  pitch]" and "[low pitch]" are one tag."""
    return tidy(str(tag or "").strip().strip("[]")).lower()


def tags_in(text):
    """[(key, shown)] for each tag in the text, in order, each tag once."""
    out, seen = [], set()
    for m in LEARN_RE.finditer(text or ""):
        inner = tidy(m.group(1))
        if not inner:
            continue
        k = inner.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append((k, "[" + inner + "]"))
    return out


def _weight(ms, now_ms):
    if not ms:
        return 1.0
    days = max(0.0, (now_ms - ms) / 86400000.0)
    return 1.0 + RECENT_BONUS * 0.5 ** (days / HALF_LIFE_DAYS)


def learn(uses, now_ms=None, starters=STARTERS):
    """uses: [{"text", "speaker" (or None), "ms" (when it was written, 0 if not known)}].
    Returns {"mine": [{"tag", "uses", "speakers": {speaker: uses}}] ranked over everyone,
             "order": {speaker: [tag]} that speaker's ranking (theirs first, then the others),
             "starters": [tag] the starter tags not already among the owner's own}."""
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    latest = {}                                   # (speaker, text) -> ms: a text counts once per speaker
    for u in uses or []:
        text = str((u or {}).get("text") or "")
        if "[" not in text:
            continue
        sp = u.get("speaker") if u.get("speaker") in SPEAKERS or str(u.get("speaker")).startswith("heard:") else None
        ms = u.get("ms") if isinstance(u.get("ms"), (int, float)) and not isinstance(u.get("ms"), bool) else 0
        k = (sp, text.strip())
        latest[k] = max(latest.get(k, 0), ms)
    tags = {}
    for (sp, text), ms in latest.items():
        w = _weight(ms, now_ms)
        for k, shown in tags_in(text):
            t = tags.setdefault(k, {"score": 0.0, "uses": 0, "sp": {}, "spn": {}, "spell": {}, "last": 0})
            t["score"] += w
            t["uses"] += 1
            t["last"] = max(t["last"], ms)
            if sp:
                t["sp"][sp] = t["sp"].get(sp, 0.0) + w
                t["spn"][sp] = t["spn"].get(sp, 0) + 1
            n, last = t["spell"].get(shown, (0, 0))
            t["spell"][shown] = (n + 1, max(last, ms))
    for t in tags.values():
        t["shown"] = max(t["spell"].items(), key=lambda kv: (kv[1][0], kv[1][1], kv[0]))[0]
    overall = sorted(tags, key=lambda k: (-tags[k]["score"], -tags[k]["last"], k))[:MAX_TAGS]
    order = {}
    for sp in list(SPEAKERS) + sorted({s for t in tags.values() for s in t["sp"] if s not in SPEAKERS}):
        theirs = sorted([k for k in overall if tags[k]["sp"].get(sp)],
                        key=lambda k: (-tags[k]["sp"][sp], -tags[k]["score"], -tags[k]["last"], k))
        mine = set(theirs)
        order[sp] = [tags[k]["shown"] for k in theirs + [k for k in overall if k not in mine]]
    return {"mine": [{"tag": tags[k]["shown"], "uses": tags[k]["uses"], "speakers": dict(tags[k]["spn"])}
                     for k in overall],
            "order": order,
            "starters": [s for s in starters if key_of(s) not in tags]}
