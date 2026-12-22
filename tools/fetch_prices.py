"""Collects poe.ninja economy prices into one small JSON file per game.

Runs as a shared cache (one run for every user of the app), as https://poe.ninja/docs/api asks
desktop apps to do. Only the documented economy endpoints are used.

    python tools/fetch_prices.py <output folder>
"""
import json
import pathlib
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

# Cheapest listings that a person looked up on the trade site: name -> [amount, currency, date].
# For items poe.ninja does not follow; the trade site must not be polled by programs.
MANUAL = pathlib.Path(__file__).with_name("manual_prices.json")
SITE = "https://poe.ninja"
AGENT = "poe-price-cache/1.0 (+https://github.com/AnatoliyVolik/poe-item-compare)"
PAUSE = 0.4
EXCHANGE = {
    "poe1": ("Currency", "Fragment", "Runegraft", "AllflameEmber", "Tattoo", "Omen", "DjinnCoin", "Ducat",
             "EnshroudingCrystal", "DivinationCard", "Artifact", "Oil", "DeliriumOrb", "Scarab", "Astrolabe",
             "Thread", "Fossil", "Resonator", "Essence"),
    "poe2": ("Currency", "Fragments", "Abyss", "UncutGems", "LineageSupportGems", "Essences", "SoulCores", "Idols",
             "Runes", "Ritual", "Expedition", "Delirium", "Breach", "Verisium", "Forgemarks"),
}
STASH = {
    "poe1": ("UniqueWeapon", "UniqueArmour", "UniqueAccessory", "UniqueFlask", "UniqueJewel", "UniqueTincture",
             "Incubator", "Invitation"),
    "poe2": ("UniqueWeapons", "UniqueArmours", "UniqueAccessories", "UniqueFlasks", "UniqueCharms", "UniqueJewels",
             "UniqueTablets", "PrecursorTablets"),
}


def get(path, **query):
    url = f"{SITE}{path}" + ("?" + urllib.parse.urlencode(query) if query else "")
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.load(response)
    time.sleep(PAUSE)
    return data


def with_trend(entry, line):
    """Adds price changes of the last days, in percent against the first one, when poe.ninja has them."""
    points = (line.get("sparkline") or line.get("sparkLine") or {}).get("data") or []
    if len(points) > 1:
        entry["trend"] = [None if point is None else round(point, 1) for point in points]
    return entry


def exchange_items(data, category):
    names = {item["id"]: item["name"] for item in data.get("items") or []}
    names.update({item["id"]: item["name"] for item in data["core"]["items"] if item["id"] not in names})
    for line in data.get("lines") or []:
        if line["id"] in names and line.get("primaryValue"):
            yield with_trend({"name": names[line["id"]], "value": line["primaryValue"], "category": category,
                              "volume": round(line.get("volumePrimaryValue") or 0, 2)}, line)


def stash_items(game, data, category, to_primary):
    """Uniques: one entry per name. Rolls and links change the price, so the range is kept."""
    found = {}
    for line in data.get("lines") or []:
        value = line.get("primaryValue") if game == "poe2" else (line.get("chaosValue") or 0) * to_primary
        if value and not line.get("links"):
            found.setdefault(line["name"], []).append((value, line.get("listingCount") or 0, line))
    for name, values in found.items():
        prices = sorted(value for value, _, _ in values)
        entry = {"name": name, "value": prices[0], "category": category, "listings": sum(n for _, n, _ in values)}
        if prices[-1] > prices[0]:
            entry["max"] = prices[-1]
        yield with_trend(entry, min(values, key=lambda found: found[0])[2])


def manual_items(table, league, items):
    """Hand-checked prices of this league at today's currency rates; poe.ninja's own price wins."""
    if table.get("league") != league:
        return []
    known = {item["name"]: item["value"] for item in items}
    return [{"name": name, "value": amount * known[currency], "seen": seen}
            for name, (amount, currency, seen) in table["prices"].items() if name not in known and currency in known]


def collect(game):
    league = get(f"/{game}/api/economy/leagues")[0]
    items, core, failed = [], None, []
    for kind in EXCHANGE[game]:
        try:
            data = get(f"/{game}/api/economy/exchange/current/overview", league=league["id"], type=kind)
            core = core or data["core"]
            items += exchange_items(data, kind)
        except (urllib.error.URLError, KeyError, ValueError) as error:
            failed.append(f"{kind}: {error}")
    if not core or len(items) < 50:
        raise SystemExit(f"{game}: no currency prices ({failed})")
    chaos = 1 if core["primary"] == "chaos" else 1 / core["rates"]["chaos"]
    for kind in STASH[game]:
        try:
            data = get(f"/{game}/api/economy/stash/current/item/overview", league=league["id"], type=kind)
            items += stash_items(game, data, kind, chaos)
        except (urllib.error.URLError, KeyError, ValueError) as error:
            failed.append(f"{kind}: {error}")
    unique = {}
    for item in items:
        unique.setdefault(item["name"], item)
    table = json.loads(MANUAL.read_text(encoding="utf-8")).get(game, {})
    return {"game": game, "league": league["name"], "updated": int(time.time()), "source": "poe.ninja",
            "primary": core["primary"], "rates": core["rates"], "failed": failed, "items": list(unique.values()),
            "manual": manual_items(table, league["name"], unique.values())}


def main():
    folder = pathlib.Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for game in EXCHANGE:
        data = collect(game)
        (folder / f"{game}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(game, data["league"], len(data["items"]), "items", data["primary"], data["rates"], data["failed"])


if __name__ == "__main__":
    main()
