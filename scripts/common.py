import json
import os
import requests

API_BASE_URL = os.environ.get("API_BASE_URL", "https://waves.forecastwave.com").rstrip("/")


def _auth_headers() -> dict:
    secret = os.environ["UPLOAD_SECRET"]
    return {
        "Authorization": f"Bearer {secret}",
        "User-Agent": "forecastwave-updater/1.0",
    }


def upload_dataset(dataset: str, payload) -> dict:
    url = f"{API_BASE_URL}/_upload/{dataset}"
    body = json.dumps(payload, ensure_ascii=False, sort_keys=(dataset == "currency")).encode("utf-8")
    resp = requests.put(
        url,
        data=body,
        headers={**_auth_headers(), "Content-Type": "application/json; charset=utf-8"},
        timeout=30,
    )
    resp.raise_for_status()
    result = resp.json()
    print(f"[OK] Uploaded '{dataset}': {result}")
    return result


def fetch_dataset(dataset: str):
    url = f"{API_BASE_URL}/_dataset/{dataset}"
    resp = requests.get(url, headers=_auth_headers(), timeout=20)
    if resp.status_code == 404:
        return None
    resp.raise_for_status()
    return resp.json()


def notify_telegram(text: str) -> None:
    bot_token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")
    if not bot_token or not chat_id:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=10,
        )
    except Exception as exc:
        print(f"[WARN] Telegram alert failed: {exc}")
