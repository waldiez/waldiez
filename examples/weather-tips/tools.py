# SPDX-License-Identifier: Apache-2.0
# ruff: noqa: INP001 (a flow's own tools, loaded from its folder; not a package)
"""The weather tips' tool: a place's forecast from Open-Meteo, which takes no key.

Free for non-commercial use: https://open-meteo.com.
"""

import datetime as dt
from typing import NotRequired, TypedDict

import aiohttp
from pydantic import BaseModel, ValidationError

PLACES = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
TIMEOUT = aiohttp.ClientTimeout(total=30)
DAILY = (
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "precipitation_probability_max",
    "wind_gusts_10m_max",
)
#: The codes worth a word (WMO's), and what a day is called from each code on.
SKIES = {
    0: "clear",
    1: "partly cloudy",
    3: "overcast",
    45: "fog",
    51: "drizzle",
    61: "rain",
    65: "heavy rain",
    66: "freezing rain",
    71: "snow",
    75: "heavy snow",
    77: "snow",
    80: "showers",
    82: "violent showers",
    85: "snow showers",
    95: "thunderstorm",
}
DANGEROUS = {"heavy rain", "freezing rain", "heavy snow", "violent showers", "thunderstorm"}
HOT, COLD, GUSTS = 35, -10, 60


class Day(TypedDict):
    """A day's weather, in degrees Celsius and km/h; ``warnings`` is what to be careful of."""

    day: str
    sky: str
    high: float
    low: float
    rain_chance: int | None
    gusts: float
    warnings: list[str]


class Forecast(TypedDict):
    """A place's forecast, ``careful`` when a day has a warning; or the ``problem`` there was."""

    place: str
    careful: bool
    days: list[Day]
    problem: NotRequired[str]


class _Place(BaseModel):
    name: str
    latitude: float
    longitude: float
    country: str = ""
    admin1: str = ""


class _Places(BaseModel):
    results: list[_Place] = []


class _Daily(BaseModel):
    time: list[dt.date]
    weather_code: list[int]
    temperature_2m_max: list[float]
    temperature_2m_min: list[float]
    precipitation_probability_max: list[int | None]
    wind_gusts_10m_max: list[float]


class _Weather(BaseModel):
    daily: _Daily


async def get_forecast(place: str, days: int) -> Forecast:
    """Forecast the weather of a place ("Athens, Greece") for some days from today, 16 at most."""
    try:
        async with aiohttp.ClientSession(timeout=TIMEOUT, raise_for_status=True) as session:
            found = await _find(session, place)
            if found is None:
                return _none(place, f"no place called {place!r} was found")
            asked = {
                "latitude": str(found.latitude),
                "longitude": str(found.longitude),
                "daily": ",".join(DAILY),
                "forecast_days": str(days),
                "timezone": "auto",
            }
            async with session.get(FORECAST, params=asked) as response:
                daily = _Weather.model_validate_json(await response.read()).daily
    except (aiohttp.ClientError, TimeoutError) as error:
        return _none(place, f"the weather service did not answer ({type(error).__name__})")
    except ValidationError:
        return _none(place, "the weather service gave a forecast with parts missing")
    listed = [_day(daily, index) for index in range(len(daily.time))]
    where = ", ".join(part for part in (found.name, found.admin1, found.country) if part != "")
    return {"place": where, "careful": any(day["warnings"] for day in listed), "days": listed}


async def _find(session: aiohttp.ClientSession, place: str) -> _Place | None:
    """The place meant: the largest of its name, in the region or country given after a comma."""
    name, _, within = (part.strip().lower() for part in place.partition(","))
    async with session.get(PLACES, params={"name": name, "count": "10"}) as response:
        results = _Places.model_validate_json(await response.read()).results
    matching = [p for p in results if within in f"{p.admin1}, {p.country}".lower()]
    return next(iter(matching), None)


def _none(place: str, problem: str) -> Forecast:
    return {"place": place, "careful": False, "days": [], "problem": problem}


def _day(daily: _Daily, index: int) -> Day:
    """One day of the forecast, with what to be careful of."""
    sky = SKIES[max(code for code in SKIES if code <= daily.weather_code[index])]
    high, low = daily.temperature_2m_max[index], daily.temperature_2m_min[index]
    gusts = daily.wind_gusts_10m_max[index]
    warnings = [sky] if sky in DANGEROUS else []
    if high >= HOT:
        warnings.append("extreme heat")
    if low <= COLD:
        warnings.append("extreme cold")
    if gusts >= GUSTS:
        warnings.append("strong wind")
    return {
        "day": f"{daily.time[index]:%A %d %B}",
        "sky": sky,
        "high": high,
        "low": low,
        "rain_chance": daily.precipitation_probability_max[index],
        "gusts": gusts,
        "warnings": warnings,
    }
