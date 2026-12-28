"""One question about one moment, and how several models' answers become labels."""
from __future__ import annotations

import re
from collections import Counter

from almanac import places, region, taxonomy
from almanac.config import Settings
from almanac.models import Gateway, InvalidModelOutput, Request, RequestRejected

TILES = 12  # on a contact sheet
ASK = ("What are the people doing, or what is being visited, in these photos taken on one occasion? "
       "At most three, the most specific first. Only what is clearly shown.")


def request(context: dict, sheet: bytes, own: dict, level: str, tiles: int | None = None) -> Request:
    """Every dimension in one request, so the photos are paid for once. What is the same for every set comes first: providers charge
    little for a beginning they still know."""
    lines = ["A contact sheet of photos taken on one occasion. Answer from the photos; what is known of the occasion follows at the end."]
    options = {f"{g}/{k}": f"{v['name']}: {d}" for g, v in taxonomy.activities(own).items() for k, d in v["activities"].items()}
    props: dict = {}

    def ask(name, question, choices, many):
        listed = "; ".join(f"{k} = {d}" for k, d in choices.items())
        lines.append(f"{name}: {question} {'List all that apply, or none. ' if many else ''}Options: {listed}")
        one = {"type": "string", "enum": list(choices)}
        props[name] = {"type": "array", "items": one} if many else one
    ask("activity", ASK, options, True)
    for f, v in taxonomy.facets(own, for_provider=True).items():
        ask(f, v["ask"], {k: d.split(" | ")[-1] for k, d in v["options"].items()}, v.get("max") != 1)
    lines.append("seen: In one sentence of at most 25 words, what is literally visible across the tiles? No guesses, names or mood.")
    lines.append("best: Which tiles would you put in an album? At most three, best first. Tile 1 is top left, counting along each row.")
    props["seen"] = {"type": "string"}
    props["best"] = {"type": "array", "items": {"type": "integer", "enum": list(range(1, TILES + 1))}}
    schema = {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}

    where = context["towns"] if level in ("name", "coordinates") else sorted({x.split(", ")[-1] for x in context["towns"]})
    about = ["THE OCCASION\n" + context["taken"] + ("" if level == "off" else "\nPlace: " + ("; ".join(where) or "unknown"))
             + "\nLocal image tagger, match strength: " + context["tags"] + places.text(context, level) + (region.day_text(context) if level != "off" else "")
             + ("\nChoose a celebration or holiday only if the photos show it; a day in the calendar alone is no reason." if context.get("days") and level != "off" else "")]
    known = context.get("region") if level != "off" else None
    if known and (known["food"] or known["customs"]):  # as words to choose from, not as something to find
        about.append("Common in this country. Use such a word in `seen` only if the thing itself is plainly visible; most photos show none of them. "
                     + " ".join(f"{k.capitalize()}: {', '.join(known[k])}." for k in ("food", "customs") if known[k]))
    about.append(f"The sheet has {tiles or min(context.get('photos', TILES), TILES)} tiles.")
    return Request("detect", "\n".join(lines), schema, (sheet,), max_tokens=3000, about="\n".join(about))


def seen(answers: dict[str, dict]) -> list[str]:
    return [" ".join(str(a["seen"]).split())[:200] for a in answers.values() if a.get("seen")]


PLAIN = set("a an and are as at by for from her his in into is it its near of off on one or out over some the their them there these they this through to under up while with "
            "tile tiles photo photos image images shot shots several various many view views views showing shows shown visible plus then two three four other another person people "
            "man men woman women wearing holding standing sitting seated stand stands sit sits".split())


def agreed(texts: list[str]) -> list[str]:
    """The words for things that at least two models used, as the first of them wrote them. One model alone may have misread a picture."""
    stem = lambda w: re.sub(r"(ies|es|s|ing|ed)$", "", w) if len(w) > 4 else w
    said = [{stem(w): w for w in reversed(re.findall(r"[^\W\d_]{3,}", t.casefold())) if w not in PLAIN} for t in texts]
    count = Counter(k for x in said for k in x)
    return list(dict.fromkeys(next(x[k] for x in said if k in x) for x in said for k in reversed(x) if count[k] > 1))[:15]


MEDICAL = re.compile(r"(?i)\b(blood|hospitals?|nurses?|syringes?|needles?|injections?|surgery|surgical|intravenous|bandag\w+|ultrasound|clinic|patients?|medical)\b")


def medical(answers: dict[str, dict]) -> bool:
    """One model that sees medical care is enough: such photos are held back, and nothing is written about them."""
    return any(MEDICAL.search(t) for t in seen(answers))


def untold(conn, moments) -> set[str]:
    """Those of these sets in which any answer ever given speaks of medical care, whatever photos it was about. Nothing is told of them."""
    said: dict[str, dict] = {}
    for m, who, a in conn.execute("SELECT moment_id, source, answer FROM almanac.answer WHERE moment_id = ANY(%s)", (sorted(moments),)):
        said.setdefault(m, {})[who] = a
    return {m for m, answers in said.items() if medical(answers)}


def best(answers: dict[str, dict]) -> Counter:
    """{tile, counted from 0: how many models chose it}"""
    return Counter(t - 1 for a in answers.values() for t in dict.fromkeys(a.get("best", [])[:3]))


def sure(answer: dict) -> bool:
    return any(a != "other/other" for a in answer.get("activity", []))


def ask(gateway: Gateway, settings: Settings, route: str, req: Request, owner, known: dict | None = None):
    """Yields (model name, answer). `known` holds answers already stored, which are not asked for again."""
    r, got, failed = settings.routes[route], False, None
    for name in r.models:
        answer = (known or {}).get(name)
        if answer is None:
            try:
                answer = gateway.run(settings.models[name], req, [owner])
            except (InvalidModelOutput, RequestRejected) as e:
                failed = e  # one model's bad reply does not lose the others'
                continue
            yield name, answer
        got = True
        if r.how == "first" or r.how == "cascade" and sure(answer):
            return
    if failed and not got:
        raise failed


def asked(conn, moment: str) -> dict[str, dict]:
    """{model: answer} given for the very sheet this set has now: those models need not be asked again."""
    same = {r[0] for r in conn.execute("SELECT a.source FROM almanac.answer a JOIN almanac.moment m ON m.id = a.moment_id WHERE m.id=%s AND a.tiles IS NOT DISTINCT FROM m.tiles", (moment,))}
    return {k: v for k, v in current(conn, moment).items() if k in same}


def current(conn, moment: str) -> dict[str, dict]:
    """{who: answer} for a set as it is now. What a model said of other photos than the set still shows does not count: its words
    could tell of one that was taken out. What a person said of it stays. Always in the same order: a card that only reads
    differently would have all its texts written, and paid for, again."""
    return current_all(conn, [moment]).get(moment, {})


def current_all(conn, moments) -> dict[str, dict[str, dict]]:
    """{set: {who: answer}} for many at once, which is much quicker than one after the other."""
    out: dict = {}
    if moments := sorted(moments):
        for m, who, answer in conn.execute("""
                SELECT a.moment_id, a.source, a.answer FROM almanac.answer a, LATERAL (SELECT ARRAY(SELECT asset_id FROM almanac.moment_asset
                    WHERE moment_id = a.moment_id AND left_out IS NULL) AS now) s
                WHERE a.moment_id = ANY(%s) AND (a.source='person' OR cardinality(a.photos) > 0 AND a.photos <@ s.now AND s.now <@ a.photos)
                ORDER BY a.moment_id, a.created_at, a.source""", (moments,)).fetchall():
            out.setdefault(m, {})[who] = answer
    return out


def labels(answers: dict[str, dict], hobbies: list[str] = ()) -> dict:
    """{dimension: {"yes": [...], "maybe": [...]}}. A person's answer stands alone. Otherwise two models must
    agree; a single model is enough when only one answered, or when it names one of the person's hobbies."""
    if "person" in answers:
        return {f: {"yes": v, "maybe": []} for f, v in answers["person"].items() if isinstance(v, list)}
    votes: dict[str, Counter] = {}
    for a in answers.values():
        for f, v in a.items():
            if f in ("seen", "best"):
                continue
            values = list(dict.fromkeys(v if isinstance(v, list) else [v]))
            votes.setdefault(f, Counter()).update(values[:3] if f == "activity" else values)
    need = min(2, len(answers))
    return {f: {"yes": [k for k, n in c.most_common() if n >= need or k in hobbies],
                "maybe": [k for k, n in c.most_common() if n < need and k not in hobbies]} for f, c in votes.items()}
