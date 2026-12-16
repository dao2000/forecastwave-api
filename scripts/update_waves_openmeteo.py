import csv
import datetime
import sys
import time
from pathlib import Path

import requests

from common import notify_telegram, upload_dataset

ROOT = Path(__file__).resolve().parent.parent
SPOTS_CSV = ROOT / "data" / "wavespots.csv"

MARINE_URL = "https://marine-api.open-meteo.com/v1/marine"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"

MARINE_HOURLY = ",".join([
    "wave_height",
    "wave_period",
    "wave_direction",
    "swell_wave_height",
    "swell_wave_period",
    "swell_wave_direction",
    "secondary_swell_wave_height",
    "secondary_swell_wave_period",
    "secondary_swell_wave_direction",
])

WEATHER_HOURLY = "wind_speed_10m,wind_direction_10m"

PARAMS_META = [
    "waveHeight",
    "wavePeriod",
    "waveDirection",
    "secondarySwellHeight",
    "secondarySwellPeriod",
    "secondarySwellDirection",
    "swellHeight",
    "swellPeriod",
    "swellDirection",
    "windDirection",
    "windSpeed",
]


def _num(val):
    return round(float(val), 2) if val is not None else None


def _pair(val):
    v = _num(val)
    if v is None:
        return None
    return {"meteo": v, "noaa": v}


def _single(val):
    v = _num(val)
    if v is None:
        return None
    return {"noaa": v}


def _get_json_with_retry(url: str, params: dict, attempts: int = 3) -> dict:
    last_exc = None
    for attempt in range(1, attempts + 1):
        try:
            resp = requests.get(url, params=params, timeout=30)
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:
            last_exc = exc
            if attempt < attempts:
                time.sleep(2 * attempt)
    raise last_exc


def fetch_openmeteo_spot(lat: float, lng: float) -> dict:
    marine = _get_json_with_retry(
        MARINE_URL,
        {
            "latitude": lat,
            "longitude": lng,
            "hourly": MARINE_HOURLY,
            "forecast_days": 8,
            "timezone": "UTC",
        },
    ).get("hourly", {})

    weather = _get_json_with_retry(
        WEATHER_URL,
        {
            "latitude": lat,
            "longitude": lng,
            "hourly": WEATHER_HOURLY,
            "wind_speed_unit": "ms",
            "forecast_days": 8,
            "timezone": "UTC",
        },
    ).get("hourly", {})

    m_times = marine.get("time", [])
    if not m_times:
        raise RuntimeError("Open-Meteo Marine returned empty time array")

    wind_by_time = {}
    w_times = weather.get("time", [])
    w_speeds = weather.get("wind_speed_10m", [])
    w_dirs = weather.get("wind_direction_10m", [])
    for idx, t in enumerate(w_times):
        wind_by_time[t] = (
            w_speeds[idx] if idx < len(w_speeds) else None,
            w_dirs[idx] if idx < len(w_dirs) else None,
        )

    hours = []
    for idx, t in enumerate(m_times):
        iso_time = f"{t}:00+00:00" if len(t) == 16 else t
        w_speed, w_dir = wind_by_time.get(t, (None, None))

        entry = {"time": iso_time}
        mapping = [
            ("waveHeight", _pair(marine.get("wave_height", [None])[idx])),
            ("wavePeriod", _pair(marine.get("wave_period", [None])[idx])),
            ("waveDirection", _pair(marine.get("wave_direction", [None])[idx])),
            ("swellHeight", _pair(marine.get("swell_wave_height", [None])[idx])),
            ("swellPeriod", _pair(marine.get("swell_wave_period", [None])[idx])),
            ("swellDirection", _pair(marine.get("swell_wave_direction", [None])[idx])),
            ("secondarySwellHeight", _single(marine.get("secondary_swell_wave_height", [None])[idx])),
            ("secondarySwellPeriod", _single(marine.get("secondary_swell_wave_period", [None])[idx])),
            ("secondarySwellDirection", _single(marine.get("secondary_swell_wave_direction", [None])[idx])),
            ("windSpeed", _single(w_speed)),
            ("windDirection", _single(w_dir)),
        ]
        for key, val in mapping:
            if val is not None:
                entry[key] = val

        # Keep only hours that have actual wave data
        if "waveHeight" in entry:
            hours.append(entry)

    if len(hours) < 48:
        raise RuntimeError(f"Expected >= 48 valid wave hours, got {len(hours)}")

    return {
        "hours": hours,
        "meta": {
            "lat": lat,
            "lng": lng,
            "params": PARAMS_META,
            "source": ["open-meteo"],
            "start": hours[0]["time"][:16].replace("T", " "),
            "end": hours[-1]["time"][:16].replace("T", " "),
            "updatedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M"),
        },
    }


def main() -> None:
    wave_list = []
    errors = []

    with SPOTS_CSV.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    for row in rows:
        spot = row["location"].strip()
        lat = float(row["lat"])
        lng = float(row["lng"])
        print(f"Fetching Open-Meteo waves for {spot} ({lat}, {lng})...")
        try:
            data = fetch_openmeteo_spot(lat, lng)
            wave_list.append({"tide_spot": spot, "days": data})
            print(f"  OK {spot}: {len(data['hours'])} hours")
        except Exception as exc:
            errors.append(f"{spot}: {exc}")
            print(f"  ERR {spot}: {exc}", file=sys.stderr)
        time.sleep(0.2)

    if not wave_list:
        raise RuntimeError("No Open-Meteo spots fetched: " + "; ".join(errors))

    upload_dataset("waves_om", wave_list)

    if errors:
        msg = "forecastwave-api: update_waves_openmeteo partial errors: " + "; ".join(errors)
        notify_telegram(msg)
        print(f"[WARN] {msg}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        notify_telegram(f"forecastwave-api: update_waves_openmeteo FAILED: {exc}")
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
