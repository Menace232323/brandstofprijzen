#!/usr/bin/env python3
"""
Haalt dagelijks de brandstofprijzen op van de stations in stations.json
en schrijft ze naar data/prijzen.json.

Bronnen, in volgorde van voorrang per station:
  1. iesberts  - eigen prijzen-endpoint van iesberts.com (alleen Iesberts)
  2. tankmaat  - stationspagina op tankmaat.nl (met 'gewijzigd'-tijdstip)
  3. tankslim  - stationspagina op tankslim.app (met 'ververst'-tijdstip)

Per brandstof:
  prijs            gekozen prijs (hoogste voorrang die een waarde heeft)
  bron             welke bron die prijs leverde
  gewijzigd_bron   wanneer de bron zegt dat de prijs gewijzigd is (indien bekend)
  prijs_sinds      sinds wanneer WIJ deze prijs zien (uit vorige run)
  alle_bronnen     de waarde per bron, ter vergelijking

Alleen standaardbibliotheek (Python 3.9+).
Gebruik:  python3 fetch_prijzen.py [--dry-run]
"""

import argparse
import html
import json
import re
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent
STATIONS = ROOT / "stations.json"
OUTPUT = ROOT / "data" / "prijzen.json"
TZ = ZoneInfo("Europe/Amsterdam")
UA = "brandstofprijzen-dagelijks/1.0 (prive gebruik, 1x per dag)"
PRIORITY = ["iesberts", "tankmaat", "tankslim"]
FUELS = ["euro95"]  # alleen deze brandstoffen in de uitvoer

MAANDEN = {
    "jan": 1, "januari": 1, "feb": 2, "februari": 2, "mrt": 3, "maart": 3,
    "apr": 4, "april": 4, "mei": 5, "jun": 6, "juni": 6, "jul": 7, "juli": 7,
    "aug": 8, "augustus": 8, "sep": 9, "sept": 9, "september": 9,
    "okt": 10, "oktober": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}

FUEL_MAP = {
    # iesberts.com
    "euro 95": "euro95", "super plus 98": "euro98", "diesel": "diesel",
    "lpg": "lpg", "hvo 100": "hvo100",
    # tankmaat.nl
    "euro 95 (e10)": "euro95", "super 98 (e5)": "euro98", "diesel (b7)": "diesel",
    "hvo100": "hvo100", "autogas": "lpg",
    # tankslim.app
    "euro 98": "euro98",
}


def fuel_key(label: str):
    return FUEL_MAP.get(re.sub(r"\s+", " ", label).strip().lower())


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "nl"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def to_float(txt: str) -> float:
    return round(float(txt.replace("€", "").replace(" ", "").replace(",", ".")), 3)


def dutch_datetime(day: int, month: int, hh: int, mm: int, now: datetime) -> str:
    """Datum zonder jaartal: kies het jaar zodat de datum niet in de toekomst ligt."""
    dt = datetime(now.year, month, day, hh, mm, tzinfo=TZ)
    if (dt - now).total_seconds() > 86400:  # meer dan een dag in de toekomst -> vorig jaar
        dt = dt.replace(year=now.year - 1)
    return dt.isoformat(timespec="minutes")


# ---------------------------------------------------------------- parsers

def parse_iesberts(raw: str) -> dict:
    data = json.loads(raw)
    out = {}
    for p in data.get("prijzen", []):
        k = fuel_key(p.get("brandstof", ""))
        if not k or p.get("prijs") in (None, ""):
            continue
        upd = p.get("updated_date")
        if upd:
            upd = datetime.fromisoformat(upd).replace(tzinfo=timezone.utc).astimezone(TZ).isoformat(timespec="minutes")
        out[k] = {"prijs": to_float(p["prijs"]), "gewijzigd_bron": upd}
    return out


TM_BLOCK = re.compile(
    r"<h3[^>]*>([^<]+)</h3>\s*<p[^>]*>\s*(€\s*[\d.,]+)\s*</p>\s*<p[^>]*>([^<]*)</p>", re.S)
TM_WHEN = re.compile(r"gewijzigd\s+(\d{1,2})\s+([a-z]+)\s+om\s+(\d{1,2}):(\d{2})", re.I)


def parse_tankmaat(raw: str, now: datetime) -> dict:
    out = {}
    for label, price, sub in TM_BLOCK.findall(raw):
        k = fuel_key(html.unescape(label))
        if not k or k in out:
            continue
        when = None
        m = TM_WHEN.search(html.unescape(sub))
        if m and m.group(2).lower() in MAANDEN:
            when = dutch_datetime(int(m.group(1)), MAANDEN[m.group(2).lower()],
                                  int(m.group(3)), int(m.group(4)), now)
        out[k] = {"prijs": to_float(price), "gewijzigd_bron": when}
    return out


TS_LABEL = re.compile(r'<p class="font-semibold text-on-surface">([^<]+)</p>')
TS_PRICE = re.compile(r"<strong[^>]*>(.*?)</strong>", re.S)
TS_CHECKED = re.compile(r"text-price-update.*?</svg>\s*([^<]+)</p>", re.S)
TS_WHEN = re.compile(r"(\d{1,2})\s+([a-z]+)\.?\s*·\s*(\d{1,2}):(\d{2})", re.I)


def parse_tankslim(raw: str, now: datetime):
    out = {}
    for art in raw.split("<article")[1:]:
        art = art.split("</article>")[0]
        lm, pm = TS_LABEL.search(art), TS_PRICE.search(art)
        if not lm or not pm:
            continue
        k = fuel_key(html.unescape(lm.group(1)))
        price_txt = re.sub(r"<[^>]+>", "", pm.group(1))
        if k and k not in out and re.search(r"\d", price_txt):
            out[k] = {"prijs": to_float(html.unescape(price_txt)), "gewijzigd_bron": None}
    checked = None
    cm = TS_CHECKED.search(raw)
    if cm:
        wm = TS_WHEN.search(html.unescape(cm.group(1)))
        if wm and wm.group(2).lower() in MAANDEN:
            checked = dutch_datetime(int(wm.group(1)), MAANDEN[wm.group(2).lower()],
                                     int(wm.group(3)), int(wm.group(4)), now)
    return out, checked


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="niet wegschrijven, alleen tonen")
    args = ap.parse_args()

    now = datetime.now(TZ)
    stations = json.loads(STATIONS.read_text(encoding="utf-8"))
    previous = {}
    if OUTPUT.exists():
        try:
            previous = {s["id"]: s for s in json.loads(OUTPUT.read_text(encoding="utf-8")).get("stations", [])}
        except (ValueError, KeyError):
            previous = {}

    cache, errors, result = {}, [], []
    for st in stations:
        per_source, checked = {}, None
        for src in PRIORITY:
            url = st.get(src)
            if not url:
                continue
            try:
                if url not in cache:
                    cache[url] = fetch(url)
                    time.sleep(1.5)  # rustig aan
                raw = cache[url]
                if src == "iesberts":
                    per_source[src] = parse_iesberts(raw)
                elif src == "tankmaat":
                    per_source[src] = parse_tankmaat(raw, now)
                else:
                    per_source[src], checked = parse_tankslim(raw, now)
                if not per_source[src]:
                    errors.append(f"{st['id']}/{src}: geen prijzen gevonden (pagina veranderd?)")
            except Exception as e:  # noqa: BLE001
                errors.append(f"{st['id']}/{src}: {type(e).__name__}: {e}")

        fuels = [f for f in FUELS if any(f in d for d in per_source.values())]
        prev_fuels = previous.get(st["id"], {}).get("prijzen", {})
        prijzen = {}
        for f in fuels:
            src = next(s for s in PRIORITY if f in per_source.get(s, {}))
            chosen = per_source[src][f]
            prev = prev_fuels.get(f)
            if prev and prev.get("prijs") == chosen["prijs"] and prev.get("prijs_sinds"):
                sinds = prev["prijs_sinds"]
            else:
                sinds = chosen["gewijzigd_bron"] if not prev and chosen["gewijzigd_bron"] \
                    else now.isoformat(timespec="minutes")
            prijzen[f] = {
                "prijs": chosen["prijs"],
                "bron": src,
                "gewijzigd_bron": chosen["gewijzigd_bron"],
                "prijs_sinds": sinds,
                "alle_bronnen": {s: per_source[s][f]["prijs"] for s in PRIORITY if f in per_source.get(s, {})},
            }
        result.append({
            "id": st["id"], "naam": st["naam"], "adres": st["adres"],
            "tankslim_ververst_op": checked,
            "prijzen": prijzen,
        })

    doc = {
        "opgehaald_op": now.isoformat(timespec="seconds"),
        "bronnen_voorrang": [s for s in PRIORITY if any(st.get(s) for st in stations)],
        "brandstoffen": FUELS,
        "stations": result,
        "fouten": errors,
    }
    text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    if args.dry_run:
        print(text)
    else:
        OUTPUT.parent.mkdir(exist_ok=True)
        OUTPUT.write_text(text, encoding="utf-8")
        print(f"Geschreven: {OUTPUT} ({len(result)} stations, {len(errors)} fouten)")
    for e in errors:
        print("FOUT:", e, file=sys.stderr)
    # exitcode 2 als er helemaal niets is opgehaald
    if not any(s["prijzen"] for s in result):
        sys.exit(2)


if __name__ == "__main__":
    main()
