import os
import sys
import requests

from common import notify_telegram, upload_dataset


def main() -> None:
    api_key = os.environ["EXCHANGERATE_API_KEY"]
    url = f"https://v6.exchangerate-api.com/v6/{api_key}/latest/USD"

    resp = requests.get(url, timeout=20)
    resp.raise_for_status()
    data = resp.json()

    if data.get("result") != "success":
        raise RuntimeError(f"ExchangeRate API error: {data}")

    for field in ("documentation", "terms_of_use", "time_next_update_unix", "time_next_update_utc"):
        data.pop(field, None)

    print("Currency updated:", data.get("time_last_update_utc"))
    upload_dataset("currency", data)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        notify_telegram(f"forecastwave-api: update_currency FAILED: {exc}")
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
