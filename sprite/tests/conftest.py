import json
import shutil
import zipfile

import numpy as np
import pytest

from penpal import birth, fake, hand, pal, store, world

PLACE = {
    "id": 1, "name": "Leeuwarden", "country": "The Netherlands", "lat": 53.2, "lon": 5.8,
    "timezone": "Europe/Amsterdam", "population": 124481,
}
TOWNS = [  # name, also, lat, lon, kind, country, population, timezone
    ("Leeuwarden", "Ljouwert,Leovardia", 53.2, 5.8, "PPLA", "NL", 124481, "Europe/Amsterdam"),
    ("Amsterdam", "", 52.37, 4.89, "PPLC", "NL", 741636, "Europe/Amsterdam"),
    ("Reykjavík", "Reykjavik", 64.13, -21.9, "PPLC", "IS", 118918, "Atlantic/Reykjavik"),
    ("Westend", "", 53.21, 5.81, "PPLX", "NL", 9000, "Europe/Amsterdam"),
    ("Taveuni", "", -16.8, 179.98, "PPL", "FJ", 9000, "Pacific/Fiji"),
]
WEATHER = {
    "current": {"temperature_2m": 4.2, "weather_code": 61, "wind_speed_10m": 20.1},
    "daily": {
        "weather_code": [63], "temperature_2m_max": [6.1], "temperature_2m_min": [1.8], "precipitation_sum": [3.2],
        "sunrise": ["2026-11-23T08:17"], "sunset": ["2026-11-23T16:32"],
    },
}


def scribble(lines, style, bias, seed, line_seeds={}):
    """Stands in for the handwriting model, which tests run without."""
    moves = np.tile([[2.0, 8, 0], [2.0, -8, 0], [2.0, 8, 0], [2.0, -8, 1]], (3, 1))
    return [moves for _ in lines]


def get(url, timeout=60):
    if "open-meteo" in url:
        return json.dumps(WEATHER).encode()
    raise OSError("no network in tests")


@pytest.fixture
def data(tmp_path, monkeypatch):
    root = tmp_path / "data"
    monkeypatch.setenv("PENPAL_DATA", str(root))
    monkeypatch.setattr(hand, "draw_lines", scribble)
    monkeypatch.setattr(world, "_get", get)
    store.make_tree()
    store.change_settings({"provider": {"name": "fake"}})
    rows = [
        "\t".join([str(i), name, name, also, str(lat), str(lon), "P", kind, country, *[""] * 5, str(people), "", "", zone, ""])
        for i, (name, also, lat, lon, kind, country, people, zone) in enumerate(TOWNS, 1)
    ]
    with zipfile.ZipFile(root / "cache" / world.TOWNS, "w") as archive:
        archive.writestr("cities5000.txt", "\n".join(rows) + "\n")
    (root / "cache" / world.COUNTRIES).write_text(
        "# comment\n" + "\n".join("\t".join([code, "", "", "", name]) for code, name in (
            ("NL", "The Netherlands"), ("IS", "Iceland"), ("FJ", "Fiji"),
        ))
    )
    yield root
    shutil.rmtree(root, ignore_errors=True)


@pytest.fixture
def answers(data, monkeypatch):
    """Change what the fake model says: answers["diary"] = "..." or a function of the prompt (None for the usual answer)."""
    changed, usual = {}, fake.answer

    def answer(task, prompt):
        said = changed.get(task)
        said = said(prompt) if callable(said) else said
        return usual(task, prompt) if said is None else said

    monkeypatch.setattr(fake, "answer", answer)
    return changed


@pytest.fixture
def margriet(data):
    return pal.named(birth.birth(store.new_id(), PLACE)["pal"])
