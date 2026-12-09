import os
import json
import requests

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

# Change this list later. direction is "above" or "below".
ALERTS = [
    {"symbol": "RELIANCE.NS", "direction": "above", "target": 1},
    {"symbol": "BTC-USD", "direction": "below", "target": 1},
]

STATE_FILE = "state.json"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def send(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    r = requests.post(url, data={"chat_id": CHAT_ID, "text": text}, timeout=20)
    r.raise_for_status()


def get_price(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    data = requests.get(url, headers=HEADERS, timeout=20).json()
    return float(data["chart"]["result"][0]["meta"]["regularMarketPrice"])


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


state = load_state()

for a in ALERTS:
    key = f'{a["symbol"]}|{a["direction"]}|{a["target"]}'
    try:
        price = get_price(a["symbol"])
    except Exception as e:
        print("Could not fetch", a["symbol"], e)
        continue

    if a["direction"] == "above":
        hit = price >= a["target"]
    else:
        hit = price <= a["target"]

    print(a["symbol"], price, "ALERT" if hit else "no alert")

    if hit and not state.get(key):
        send(f'Alert: {a["symbol"]} is {price:.2f} ({a["direction"]} {a["target"]})')
        state[key] = True
    elif not hit:
        state[key] = False

with open(STATE_FILE, "w") as f:
    json.dump(state, f)