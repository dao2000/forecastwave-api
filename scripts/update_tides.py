import csv
import datetime
import io
import sys
from pathlib import Path

import pandas as pd
import requests
from bs4 import BeautifulSoup

from common import fetch_dataset, notify_telegram, upload_dataset

ROOT = Path(__file__).resolve().parent.parent
SPOTS_CSV = ROOT / "data" / "spots.csv"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


def parse_spot_tides(spot: str, url: str) -> dict:
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    html = resp.text

    soup = BeautifulSoup(html, "html.parser")
    flex = soup.find(class_="tide_flex_start")
    if flex is None:
        raise RuntimeError(f"{spot}: missing .tide_flex_start in HTML")

    day_count = len(flex.find_all("h4"))
    if day_count == 0:
        raise RuntimeError(f"{spot}: no h4 tide day headers found")

    page_data = pd.read_html(io.StringIO(html))
    today = datetime.datetime.utcnow()
    days = []

    for n in range(3, day_count * 2 + 2, 2):
        if n >= len(page_data):
            break
        tide_tmp = page_data[n].dropna()
        extremes = []
        date_sun = None

        for i in range(len(tide_tmp)):
            dt = datetime.datetime.strptime(str(tide_tmp.iloc[i, 1]), "%H:%M %p(%a %d %B)")
            year = today.year + 1 if (today.month == 12 and dt.month in (1, 2)) else today.year
            date_sun = datetime.datetime(year, dt.month, dt.day)

            tide_extr = ""
            tide_h = 0
            tide_m = 0
            tide_height = 0.0

            for j in range(tide_tmp.shape[1]):
                cell = str(tide_tmp.iloc[i, j])
                if "High" in cell or "Low" in cell:
                    tide_extr = cell.split()[0].lower()
                if " PM" in cell:
                    hh, mm = cell.split()[0].split(":")
                    tide_h = 12 if int(hh) == 12 else int(hh) + 12
                    tide_m = int(mm)
                if " AM" in cell:
                    hh, mm = cell.split()[0].split(":")
                    tide_h = 0 if int(hh) == 12 else int(hh)
                    tide_m = int(mm)
                if " m " in cell and " ft)" in cell:
                    tide_height = float(cell.split()[0].replace(",", "."))
                if " m)" in cell and " ft " in cell:
                    tide_height = float(cell.split("(")[1].split()[0].replace(",", "."))

            tide_time = date_sun + datetime.timedelta(hours=tide_h, minutes=tide_m)
            extremes.append({tide_extr: tide_height, "time": tide_time.strftime("%Y-%m-%dT%H:%M:%S")})

        if date_sun is not None and extremes:
            days.append({"tide_date": date_sun.strftime("%Y-%m-%dT%H:%M:%S"), "extremes": extremes})

    if len(days) < 14:
        raise RuntimeError(f"{spot}: expected >= 14 days, got {len(days)}")

    return {"tide_spot": spot, "days": days}


def build_tides3(current_data: list, previous_data: list | None) -> list:
    if not previous_data:
        return current_data

    prev_by_spot = {item["tide_spot"]: item["days"] for item in previous_data if "tide_spot" in item}
    merged = []

    for block in current_data:
        spot = block["tide_spot"]
        cur_days = block["days"]
        prev_days = prev_by_spot.get(spot, [])
        earlier = [d for d in prev_days if d["tide_date"] < cur_days[0]["tide_date"]]

        if earlier:
            last_day_data = earlier[-1]
            cur_min = min(datetime.datetime.strptime(d["tide_date"], "%Y-%m-%dT%H:%M:%S") for d in cur_days)
            last_day = datetime.datetime.strptime(last_day_data["tide_date"], "%Y-%m-%dT%H:%M:%S")
            if (cur_min - last_day) <= datetime.timedelta(days=1):
                merged.append({"tide_spot": spot, "days": [last_day_data] + cur_days})
                continue

        merged.append({"tide_spot": spot, "days": cur_days})

    return merged


def main() -> None:
    previous_tides = fetch_dataset("tides")

    tides_list = []
    with SPOTS_CSV.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            spot = row["location"].strip()
            url = row["url"].strip()
            print(f"Scraping tides for {spot}...")
            tides_list.append(parse_spot_tides(spot, url))

    upload_dataset("tides", tides_list)
    tides3_list = build_tides3(tides_list, previous_tides)
    upload_dataset("tides3", tides3_list)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        notify_telegram(f"forecastwave-api: update_tides FAILED: {exc}")
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
