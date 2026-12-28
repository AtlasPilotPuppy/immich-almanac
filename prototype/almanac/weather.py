"""What the weather was like in the area. A hint for writers: a snowy day, a windy hike, a hail storm.

Hourly weather of the whole world on a grid of about 25 km (ERA5, from Google's public copy; days recent to about a week), and
the daily list of hail reports of the United States (NOAA). Both are read as whole-world or whole-country files and looked up here,
so a request tells which hour was of interest, never where. Values already looked up are kept in a private file.
Contains modified Copernicus Climate Change Service information. Neither the European Commission nor ECMWF is responsible for its use.
"""
from __future__ import annotations

import csv
import io
import json
import os
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np

from almanac.moments.timeline import km

GRID = "https://storage.googleapis.com/gcp-public-data-arco-era5/ar/full_37-1h-0p25deg-chunk-1.zarr-v3"
HAIL = "https://www.spc.noaa.gov/climo/reports/{:%y%m%d}_rpts_hail.csv"
START = datetime(1900, 1, 1, tzinfo=timezone.utc)
TEMP, GUST, CLOUD, RAIN, SNOW, LYING, GROUND = ("2m_temperature", "10m_wind_gust_since_previous_post_processing", "total_cloud_cover",
                                                "total_precipitation", "snowfall", "snow_depth", "geopotential_at_surface")
BEFORE = 6        # hours of snowfall before an occasion that still show
HAIL_KM, HAIL_HOURS = 30, 2


def hour(at: datetime) -> int:
    return int((at - START).total_seconds() // 3600)


def cell(lat, lon) -> tuple[int, int]:
    return round((90 - lat) * 4), round((lon % 360) * 4) % 1440


def wanted(first: datetime, last: datetime) -> list[tuple[str, int]]:
    """The files one occasion needs: (what, hour)."""
    a, b = hour(first), min(hour(last), hour(first) + 2)
    mid = (a + b + 1) // 2
    return [(v, mid) for v in (TEMP, GUST, CLOUD, LYING)] + [(RAIN, h + 1) for h in range(a, b + 1)] \
        + [(SNOW, h) for h in range(a - BEFORE + 1, b + 2)] + [(GROUND, 0)]


class Area:
    def __init__(self, folder: Path, client: httpx.Client | None = None, own: Path | None = None):
        """own: where new values are kept if the folder may only be read, as in a container."""
        self.files, self.client = [f / "area.json" for f in (folder, own) if f], client or httpx.Client(timeout=60)
        self.known = {}
        for f in self.files:
            self.known |= json.loads(f.read_text()) if f.exists() else {}
        self.reports: dict = {}

    def _read(self, item):
        (what, h), cells = item
        from numcodecs import Blosc
        try:
            r = self.client.get(f"{GRID}/{what}/{h}.0.0")
            if r.status_code != 200:
                return {}
            field = np.frombuffer(Blosc().decode(r.content), "<f4").reshape(721, 1440)
        except (httpx.HTTPError, ValueError, RuntimeError):
            return {}
        return {f"{what}|{h}|{y}|{x}": float(field[y, x]) for y, x in cells if np.isfinite(field[y, x])}

    def fetch(self, spots) -> None:
        """spots: [(first, last, lat, lon)] with times in UTC. Each file is read once for all of them."""
        need: dict = {}
        for first, last, lat, lon in spots:
            c = cell(lat, lon)
            for f in wanted(first, last):
                if f"{f[0]}|{f[1]}|{c[0]}|{c[1]}" not in self.known:
                    need.setdefault(f, set()).add(c)
        with ThreadPoolExecutor(8) as pool:
            for got in pool.map(self._read, need.items()):
                self.known |= got
        if need:
            self._keep()

    def _keep(self) -> None:
        """In the first folder that takes it. Without one the values are looked up again another time: a hint must not stop the writing."""
        for file in self.files:
            new = file.with_name(f".{file.name}.{os.getpid()}.{threading.get_ident()}")
            try:
                file.parent.mkdir(parents=True, exist_ok=True)
                with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:  # it holds rough places
                    json.dump(self.known, f)
                new.replace(file)
                return
            except OSError:
                continue

    def hail(self, first: datetime, last: datetime, lat, lon) -> str | None:
        if not (15 < lat < 72 and -170 < lon < -60):
            return None
        for day in {(t - timedelta(hours=12)).date() for t in (first, last)}:  # a file runs from noon to noon, UTC
            if day not in self.reports:
                try:
                    r = self.client.get(HAIL.format(day))
                    self.reports[day] = list(csv.DictReader(io.StringIO(r.text))) if r.status_code == 200 else []
                except httpx.HTTPError:
                    self.reports[day] = []
            for x in self.reports[day]:
                try:
                    at = datetime(day.year, day.month, day.day, int(x["Time"][:2]), int(x["Time"][2:]), tzinfo=timezone.utc)
                    at += timedelta(days=at.hour < 12)
                    far = float(km(np.array([lat, lon]), np.array([[float(x["Lat"]), float(x["Lon"])]]))[0])
                    size = float(x["Size"]) / 100 * 2.54
                except (KeyError, TypeError, ValueError):
                    continue
                if far <= HAIL_KM and first - timedelta(hours=HAIL_HOURS) <= at <= last + timedelta(hours=HAIL_HOURS):
                    return f"hail up to {size:.0f} cm was reported {far:.0f} km away around that time"
        return None

    def line(self, first: datetime, last: datetime, lat, lon, height=None) -> str | None:
        """'about 2 °C, windy, snow fell in the hours before', or None without data."""
        y, x = cell(lat, lon)
        got: dict = {}
        for what, h in wanted(first, last):
            if (v := self.known.get(f"{what}|{h}|{y}|{x}")) is not None:
                got.setdefault(what, []).append(v)
        if TEMP not in got:
            return None
        t = got[TEMP][0] - 273.15
        if height is not None and GROUND in got:  # a valley is warmer than the average of its mountains
            t -= 6.5 * float(np.clip(height - got[GROUND][0] / 9.80665, -2500, 2500)) / 1000
        ground = got.get(GROUND, [0])[0] / 9.80665
        rough = abs(height - ground) > 500 if height is not None else ground > 1000  # mountains: a number would be a guess
        out = [("freezing" if t < -2 else "cold" if t < 8 else "mild" if t < 18 else "warm" if t < 27 else "hot") if rough else f"about {t:.0f} °C"]
        if GUST in got and (g := got[GUST][0] * 3.6) >= 39:
            out.append(f"{'very windy' if g >= 62 else 'windy'}, gusts to {g:.0f} km/h")
        snow, rain = sum(got.get(SNOW, [0])) * 1000, sum(got.get(RAIN, [0])) * 1000
        if snow >= 1:  # millimetres of water, about as many centimetres of snow
            out.append(f"about {snow:.0f} cm of fresh snow in the last hours" if t <= 2 else "fresh snow higher up" + (", rain or sleet lower down" if rain >= 0.5 else ""))
        elif rain >= 0.5:
            out.append("heavy rain" if rain >= 5 else "rain" if rain >= 1.5 else "light rain")
        if CLOUD in got and rain < 0.5:
            c = got[CLOUD][0]
            out.append("clear sky" if c < 0.2 else "some clouds" if c < 0.6 else "mostly cloudy" if c < 0.9 else "overcast")
        if LYING in got and got[LYING][0] >= 0.01:
            out.append("snow lying in the area, perhaps only higher up" if t > 2 else "snow lying in the area")
        if h := self.hail(first, last, lat, lon):
            out.append(h)
        return ", ".join(out)
