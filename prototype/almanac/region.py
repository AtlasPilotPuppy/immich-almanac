"""What people know who know a country: its festivals, dishes and customs. A hint for models that look and for those that write.
Kept as local files for the whole world, so nobody learns which country was asked about.

Wikidata (CC0): dishes by country of origin. python-holidays (MIT): festivals, also those that move. contracts/knowledge: customs."""
from __future__ import annotations

import json
import re
import time
import tomllib
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

CUSTOMS = tomllib.loads((Path(__file__).resolve().parents[2] / "contracts/knowledge/customs.toml").read_text())
DAYS = tomllib.loads((Path(__file__).resolve().parents[2] / "contracts/knowledge/days.toml").read_text())
COUNTRIES = "https://download.geonames.org/export/dump/countryInfo.txt"
WIKIDATA = "https://query.wikidata.org/sparql"
DISHES = """SELECT ?label ?code ?links ?is WHERE {
  { ?item wdt:P31/wdt:P279? wd:Q746549 } UNION { ?item wdt:P279/wdt:P279? wd:Q746549 }
  ?item wdt:P495 ?c ; wikibase:sitelinks ?links . FILTER(?links >= 8) ?c wdt:P297 ?code .
  ?item rdfs:label ?label . FILTER(LANG(?label)="en") OPTIONAL { ?item schema:description ?is . FILTER(LANG(?is)="en") } }"""
SPELLED = {"united states of america": "US", "czech republic": "CZ", "türkiye": "TR", "holland": "NL", "burma": "MM", "swaziland": "SZ"}
MOST, SAID = 60, 25   # dishes kept of a country, and told to a model
LIKELY = 0.1          # the local tagger's strength for a kept day. Alone it means little, on the very day hardly anything else has it
NEAR = 2              # days: a festival is worth a mention so long before and after it


def _clean(x, most: int) -> str:
    return " ".join("".join(c for c in str(x or "") if c.isprintable() and c not in "<>{}[]").split())[:most]


class Region:
    def __init__(self, codes: dict[str, str], dishes: dict[str, list]):
        self.codes, self.dishes = codes, dishes  # {country: code}, {code: [[name, what it is], ...]}, the best known first

    def code(self, country: str | None) -> str | None:
        c = (country or "").casefold().strip()
        return SPELLED.get(c) or self.codes.get(c)

    def words(self, country: str | None, food: bool) -> dict[str, list[str]]:
        """What a model that looks at photos from there may recognise. food: something on them looks like a meal."""
        code = self.code(country)
        return {"food": [n for n, _ in self.dishes.get(code, [])[:SAID]] if food else [],
                "customs": [v["words"][0] for v in CUSTOMS.values() if code in v["where"]]}

    def named(self, country: str | None, texts) -> list[tuple[str, str, str]]:
        """(dish or custom, its name, what it is) for those these texts speak of."""
        code, text = self.code(country), " ".join(texts).casefold()
        said = lambda words: any(re.search(rf"\b{re.escape(w.casefold())}\b", text) for w in words)
        out = [("custom", v["words"][0], v["is"]) for v in CUSTOMS.values() if code in v["where"] and said(v["words"])]
        return out + [("dish", n, what) for n, what in self.dishes.get(code, []) if what and said([n])][:3]

    def festivals(self, country: str | None, day: date) -> list[str]:
        code = self.code(country)
        if not code:
            return []
        out = []
        for n in sorted(range(-NEAR, NEAR + 1), key=abs):
            for name in _on(code, day + timedelta(n)):
                ago = f"{abs(n)} day{'s' if abs(n) > 1 else ''}"
                out.append(name if n == 0 else f"{name} was {ago} before" if n < 0 else f"{name} is {ago} later")
        return out[:4]


    def kept(self, country: str | None, day: date, hour: int, tags: str, names: dict[str, str]) -> list[dict]:
        """What this very day is, and whether these photos look like it. [{name, looks, likely}]. tags: the local tagger's line; names: {activity: how it is
        called there}. After midnight the evening before still counts."""
        code, out = self.code(country), []
        if not code:
            return out
        said = {m[1]: float(m[2]) for m in re.finditer(r"(?:^|, )(.+?) (\d\.\d+)(?=, |$)", tags or "")}
        for name in dict.fromkeys([*(_on(code, day - timedelta(1)) if hour < 4 else ()), *_on(code, day)]):
            known = next((v for v in DAYS.values() if code in v.get("where", [code]) and any(re.search(rf"\b{re.escape(w)}\b", name.casefold()) for w in v["says"])), {})
            out.append({"name": name, "looks": known.get("looks"), "likely": said.get(names.get(known.get("tag"), ""), 0) >= LIKELY})
        return sorted(out, key=lambda x: (not x["likely"], not x["looks"]))[:2]


def around(code: str | None, day: date) -> list[tuple[str, int, dict]]:
    """(name, days since, what is known) of the great festivals that people also keep some days before or after, when that is when all are together."""
    return [(name, n, v) for n in sorted((x for x in range(-NEAR, NEAR + 1) if x), key=lambda x: (abs(x), x)) for name in (_on(code, day - timedelta(n)) if code else ())
            for v in DAYS.values() if v.get("signs") and code in v.get("where", [code]) and any(re.search(rf"\b{re.escape(w)}\b", name.casefold()) for w in v["says"])]


def signs(known: dict, texts) -> list[str]:
    """Which signs of a festival these texts speak of."""
    said = " ".join(texts).casefold()
    return [w[0] for w in known["signs"] if any(re.search(rf"\b{re.escape(x)}\b", said) for x in w)]


def _on(code: str, day: date) -> list[str]:
    """The kept days that fall on this date, eves included."""
    said = _calendar(code, day.year).get(day, [])
    more = [v["name"] for v in DAYS.values() if v.get("on") == f"{day:%m-%d}" and code in v.get("where", [code]) and not any(w in s.casefold() for w in v["says"] for s in said)]
    return [*more, *said]


def day_text(context: dict) -> str:
    """The line a model sees about the day."""
    return "".join(f"\nThe calendar: this day was {d['name']}." + (f" Often seen then: {d['looks']}." if d["looks"] else "")
                   + (" The local tagger thinks the photos show it." if d["likely"] else " Many people do nothing special on it.") for d in context.get("days", []))


@lru_cache(maxsize=256)
def _calendar(code: str, year: int) -> dict[date, list[str]]:
    import holidays
    try:
        kinds = holidays.country_holidays(code).supported_categories
        found = holidays.country_holidays(code, years=year, categories=[k for k in kinds if k not in ("workday", "bank", "government", "half_day")] or None, language="en_US")
    except NotImplementedError:
        return {}
    return {d: names for d, said in found.items() if (names := [n for n in map(str.strip, said.split(";")) if "observed" not in n and "substitute" not in n.lower()])}


def load(folder: Path) -> Region | None:
    try:
        known = json.loads((folder / "region.json").read_text())
    except FileNotFoundError:
        return None
    return Region(known["codes"], known["dishes"])


def tidy(rows) -> dict[str, list]:
    """{code: [[dish, what it is]]} from Wikidata's rows, the ones with most articles first."""
    best: dict[str, dict[str, tuple[int, str]]] = {}
    for r in rows:
        name, what = _clean(r["label"], 40), _clean(r.get("is"), 110)
        if name and re.fullmatch(r"[A-Z]{2}", r["code"]) and not re.fullmatch(r"Q\d+", name):
            best.setdefault(r["code"], {})[name] = max((int(r["links"]), what), best.get(r["code"], {}).get(name, (0, "")))
    return {c: [[n, what] for n, (_, what) in sorted(v.items(), key=lambda x: (-x[1][0], x[0]))[:MOST]] for c, v in best.items()}


def build(folder: Path) -> None:
    import csv
    import io

    import httpx
    agent = {"User-Agent": "almanac/0.1", "Accept": "text/csv"}
    rows = httpx.get(COUNTRIES, headers=agent, timeout=60).raise_for_status().text.splitlines()
    codes = {c[4].casefold(): c[0] for x in rows if not x.startswith("#") and len(c := x.split("\t")) > 4}
    for again in (True, True, False):
        r = httpx.get(WIKIDATA, params={"query": DISHES}, headers=agent, timeout=90)
        if r.status_code != 429 or not again:
            break
        wait = r.headers.get("Retry-After", "")
        time.sleep(min(int(wait), 300) if wait.isdigit() else 65)  # it is a free service for everybody: wait as long as it asks
    found = r.raise_for_status().text
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / "region.json.part"
    part.write_text(json.dumps({"codes": codes, "dishes": tidy(csv.DictReader(io.StringIO(found)))}, ensure_ascii=False))
    part.rename(folder / "region.json")


if __name__ == "__main__":
    import sys
    build(Path(sys.argv[1]))
