import os
import json
import requests
from datetime import datetime, timezone, timedelta

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

# Name shown in the message : Yahoo symbol
SYMBOLS = {
    "BTCUSD": "BTC-USD",
    "GOLD (XAUUSD)": "GC=F",
}
FAST = 5
SLOW = 13
STATE_FILE = "state.json"
HEADERS = {"User-Agent": "Mozilla/5.0"}
IST = timezone(timedelta(hours=5, minutes=30))


def send(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    r = requests.post(url, data={"chat_id": CHAT_ID, "text": text}, timeout=20)
    r.raise_for_status()


def get_candles(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"interval": "5m", "range": "5d"}
    data = requests.get(url, params=params, headers=HEADERS, timeout=20).json()
    result = data["chart"]["result"][0]
    times = result["timestamp"]
    closes = result["indicators"]["quote"][0]["close"]
    candles = [(t, c) for t, c in zip(times, closes) if c is not None]
    return candles[:-1]  # drop the candle that is still forming


def ema(values, period):
    k = 2 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


state = load_state()

for name, symbol in SYMBOLS.items():
    try:
        candles = get_candles(symbol)
        if len(candles) < 50:
            print(name, "not enough candles yet")
            continue
        times = [c[0] for c in candles]
        closes = [c[1] for c in candles]
        fast = ema(closes, FAST)
        slow = ema(closes, SLOW)
    except Exception as e:
        print("Could not get data for", name, e)
        continue

    print(name, "close", round(closes[-1], 2),
          "EMA9", round(fast[-1], 2), "EMA20", round(slow[-1], 2))

    last_sent = state.get(symbol, 0)
    if not isinstance(last_sent, int):
        last_sent = 0
    newest = last_sent

    # check the last 3 closed candles, in case GitHub ran a little late
    for i in range(max(1, len(closes) - 3), len(closes)):
        t = times[i]
        if t <= last_sent:
            continue
        up = fast[i - 1] <= slow[i - 1] and fast[i] > slow[i]
        down = fast[i - 1] >= slow[i - 1] and fast[i] < slow[i]
        if up or down:
            when = datetime.fromtimestamp(t + 300, tz=IST).strftime("%d %b %H:%M")
            if up:
                msg = f"🟢 {name}: EMA 9 crossed ABOVE EMA 20 (bullish)"
            else:
                msg = f"🔴 {name}: EMA 9 crossed BELOW EMA 20 (bearish)"
            msg += f"\nPrice: {closes[i]:.2f}\n5m candle closed: {when} IST"
            send(msg)
            newest = max(newest, t)

    state[symbol] = newest

with open(STATE_FILE, "w") as f:
    json.dump(state, f)
