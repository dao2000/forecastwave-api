import csv
import datetime
import os
import sys
from pathlib import Path

import arrow
import requests

from common import notify_telegram, upload_dataset

ROOT = Path(__file__).resolve().parent.parent
SPOTS_CSV = ROOT / "data" / "wavespots.csv"

STORMGLASS_PARAMS = ",".join([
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
])


def load_waves(lat: str, lng: str, api_key: str) -> dict:
    start = arrow.utcnow().floor("day").shift(days=1).shift(hours=-8)
    end = arrow.utcnow().ceil("day").shift(days=9)

    resp = requests.get(
        "https://api.stormglass.io/v2/weather/point",
        params={
            "lat": lat,
            "lng": lng,
            "source": "noaa,meteo,icon",
            "params": STORMGLASS_PARAMS,
            "start": int(start.timestamp()),
            "end": int(end.timestamp()),
        },
        headers={"Authorization": api_key},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()


def main() -> None:
    primary_key = os.environ["STORMGLASS_API_KEY"]
    secondary_key = os.environ.get("STORMGLASS_API_KEY_EXTRA", "")

    wave_list = []
    errors = []

    with SPOTS_CSV.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if row.get("enabled", "").strip().lower() != "true":
                continue
            spot = row["location"].strip()
            api_key = primary_key if spot in ("Bali", "Lombok") else (secondary_key or primary_key)
            print(f"Fetching waves for {spot} ({row['lat']}, {row['lng']})...")
            data = load_waves(row["lat"], row["lng"], api_key)
            hours = data.get("hours")
            if not isinstance(hours, list) or len(hours) < 48:
                errors.append(f"{spot}: invalid hours response ({str(data)[:160]})")
                continue

            first_dt = datetime.datetime.strptime(hours[0]["time"], "%Y-%m-%dT%H:%M:%S+00:00")
            if abs((first_dt - datetime.datetime.utcnow()).days) > 2:
                errors.append(f"{spot}: stale first timestamp {hours[0]['time']}")
                continue

            wave_list.append({"tide_spot": spot, "days": data})
            print(f"  OK {spot}: {len(hours)} hours")

    if not wave_list:
        raise RuntimeError("No valid wave spots fetched: " + "; ".join(errors))

    upload_dataset("waves", wave_list)

    if errors:
        msg = "forecastwave-api: update_waves partial errors: " + "; ".join(errors)
        notify_telegram(msg)
        print(f"[WARN] {msg}", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        notify_telegram(f"forecastwave-api: update_waves FAILED: {exc}")
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
