"""The real world: towns from GeoNames, weather from Open-Meteo, a small map from OpenStreetMap. No keys."""

import io
import json
import math
import random
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from . import models, store

GEONAMES = "https://download.geonames.org/export/dump/"
TOWNS = "cities5000.zip"
COUNTRIES = "countryInfo.txt"
SMALLEST, LARGEST = 5_000, 300_000
# Section of a town, historical, abandoned, destroyed: nobody is born there.
NOT_TOWNS = ("PPLX", "PPLH", "PPLQ", "PPLW", "PPLCH")
# "Weighted away from capitals": national ones never, regional ones seldom.
WEIGHT = {"PPLC": 0, "PPLG": 0, "PPLA": 0.25, "PPLA2": 0.6}


class NoPlace(Exception):
    pass


def _get(url, timeout=60):
    request = urllib.request.Request(url, headers={"User-Agent": "static-town-page/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def fetch_towns():
    for name in (TOWNS, COUNTRIES):
        path = store.data() / "cache" / name
        if not path.exists():
            store.write(path, _get(GEONAMES + name, 300))


def _towns():
    fetch_towns()
    cache = store.data() / "cache"
    rows = (line.split("\t") for line in (cache / COUNTRIES).read_text("utf-8").splitlines() if line[:1] != "#")
    countries = {row[0]: row[4] for row in rows}
    with zipfile.ZipFile(cache / TOWNS) as archive:
        text = archive.read(archive.namelist()[0]).decode("utf-8")
    return [
        {
            "id": int(row[0]), "name": row[1], "country": countries.get(row[8], row[8]),
            "lat": float(row[4]), "lon": float(row[5]), "timezone": row[17], "population": int(row[14]),
            "kind": row[7], "also": row[3],
        }
        for row in (line.split("\t") for line in text.split("\n") if line)
        if row[7] not in NOT_TOWNS and row[17]
    ]


def _place(town):
    return {key: town[key] for key in ("id", "name", "country", "lat", "lon", "timezone", "population")}


def random_town():
    towns = [town for town in _towns() if SMALLEST <= town["population"] <= LARGEST]
    return _place(random.choices(towns, [WEIGHT.get(town["kind"], 1) for town in towns])[0])


def town(geoname_id):
    for found in _towns():
        if found["id"] == geoname_id:
            return _place(found)
    raise NoPlace(f"no town has GeoNames id {geoname_id}")


def search(text, limit=10):
    text = text.casefold().strip()

    def rank(found):
        names = [found["name"].casefold(), *found["also"].casefold().split(",")]
        if text in names:
            return 2
        return int(any(name.startswith(text) for name in names))

    ranked = [(rank(found), found["population"], found) for found in _towns()] if text else []
    ranked = sorted((r for r in ranked if r[0]), key=lambda r: r[:2], reverse=True)
    return [_place(found) for _, _, found in ranked[:limit]]


def place_at(lat, lon, name=None):
    """A spot on the map: its nearest town supplies the timezone and country, and the name if none is given."""
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise NoPlace("those are not coordinates")

    def apart(found):
        east = (found["lon"] - lon + 180) % 360 - 180
        return (found["lat"] - lat) ** 2 + (east * math.cos(math.radians(lat))) ** 2

    near = _place(min(_towns(), key=apart))
    return near | {"lat": lat, "lon": lon, "name": name or near["name"]}


CODES = {
    0: "clear sky", 1: "mostly clear", 2: "some cloud", 3: "overcast", 45: "fog", 48: "freezing fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle", 57: "freezing drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain", 67: "freezing rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains", 80: "light showers", 81: "showers",
    82: "violent showers", 85: "snow showers", 86: "heavy snow showers", 95: "thunderstorm",
    96: "thunderstorm with hail", 99: "thunderstorm with heavy hail",
}


def weather(place):
    query = urllib.parse.urlencode({
        "latitude": place["lat"], "longitude": place["lon"], "timezone": place["timezone"], "forecast_days": 1,
        "current": "temperature_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,sunrise,sunset",
    })
    found = json.loads(_get("https://api.open-meteo.com/v1/forecast?" + query, 30))
    current, day = found["current"], {key: values[0] for key, values in found["daily"].items()}
    return {
        "now": CODES.get(current["weather_code"], "changeable"), "temperature": round(current["temperature_2m"]),
        "wind_kmh": round(current["wind_speed_10m"]), "day": CODES.get(day["weather_code"], "changeable"),
        "low": round(day["temperature_2m_min"]), "high": round(day["temperature_2m_max"]),
        "rain_mm": day["precipitation_sum"], "sunrise": day["sunrise"][-5:], "sunset": day["sunset"][-5:],
        "at": store.stamp(),
    }


def weather_words(found):
    if not found:
        return "unknown today"
    return (
        f"now {found['now']}, {found['temperature']} C, wind {found['wind_kmh']} km/h; today {found['day']}, "
        f"{found['low']} to {found['high']} C, {found['rain_mm']} mm of rain, "
        f"sunrise {found['sunrise']}, sunset {found['sunset']}"
    )


def weather_feel(found):
    """An ordinary day's weather as a person would notice it. There is no figure in it to recite."""
    if not found:
        return "unknown today"

    def warmth(degrees):
        bands = ((-10, "bitterly cold"), (0, "freezing"), (7, "cold"), (14, "cool"), (20, "mild"), (26, "warm"), (32, "hot"))
        return next((word for most, word in bands if degrees <= most), "very hot")

    low, high, wind = warmth(found["low"]), warmth(found["high"]), found["wind_kmh"]
    air = "hardly any wind" if wind < 12 else "a breeze" if wind < 30 else "windy" if wind < 50 else "a gale"
    return f"{found['day']}, {low if low == high else f'{low} early and late, {high} by day'}, {air}; just now {found['now']}"


def local_now(place):
    return store.now().astimezone(ZoneInfo(place["timezone"]))


def date_words(day: datetime):
    return f"{day:%A} {day.day} {day:%B} {day.year}"


TILE, ZOOM, MAP_W, MAP_H = 256, 10, 480, 300


def town_map(place):
    """A PNG of the place, with a dot."""
    n = 2**ZOOM
    lat = math.radians(max(-85, min(85, place["lat"])))
    x = (place["lon"] + 180) / 360 * n * TILE
    y = (1 - math.asinh(math.tan(lat)) / math.pi) / 2 * n * TILE
    left, top = x - MAP_W / 2, y - MAP_H / 2
    picture = Image.new("RGB", (MAP_W, MAP_H), "#dfe6e4")
    for tx in range(int(left // TILE), int((left + MAP_W) // TILE) + 1):
        for ty in range(max(0, int(top // TILE)), min(n - 1, int((top + MAP_H) // TILE)) + 1):
            tile = _get(f"https://tile.openstreetmap.org/{ZOOM}/{tx % n}/{ty}.png", 30)
            picture.paste(Image.open(io.BytesIO(tile)).convert("RGB"), (round(tx * TILE - left), round(ty * TILE - top)))
    draw = ImageDraw.Draw(picture)
    centre = (MAP_W / 2, MAP_H / 2)
    draw.circle(centre, 9, fill="white")
    draw.circle(centre, 6, fill="#b3392f")
    return models.png(picture)
