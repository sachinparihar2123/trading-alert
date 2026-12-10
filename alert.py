import os
import json
import requests
from datetime import datetime, timezone, timedelta

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = os.environ["CHAT_ID"]

# Name shown in message : (data source, symbol)
SYMBOLS = {
    "BTCUSD (Bitstamp)": ("bitstamp", "btcusd"),
        "GOLD (futures)": ("yahoo", "GC=F"),
}

FAST = 9
SLOW = 20
WARN_CANDLES = 3     # early warning: cross expected within this many candles
MAX_LOOKBACK = 100   # most missed candles checked in one run

STATE_FILE = "state.json"
HEADERS = {"User-Agent": "Mozilla/5.0"}
IST = timezone(timedelta(hours=5, minutes=30))


def send(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    r = requests.post(url, data={"chat_id": CHAT_ID, "text": text}, timeout=20)
    r.raise_for_status()


def get_bitstamp(pair):
    url = f"https://www.bitstamp.net/api/v2/ohlc/{pair}/"
    params = {"step": 300, "limit": 1000}
    r = requests.get(url, params=params, headers=HEADERS, timeout=20)
    rows = r.json()["data"]["ohlc"]
    candles = [(int(x["timestamp"]), float(x["close"])) for x in rows]
    candles.sort()
    return candles[:-1]  # drop the candle that is still forming


def get_yahoo(symbol):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    params = {"interval": "5m", "range": "5d"}
    data = requests.get(url, params=params, headers=HEADERS, timeout=20).json()
    result = data["chart"]["result"][0]
    times = result["timestamp"]
    closes = result["indicators"]["quote"][0]["close"]
    candles = [(t, c) for t, c in zip(times, closes) if c is not None]
    return candles[:-1]  # drop the candle that is still forming


def get_candles(source, symbol):
    if source == "bitstamp":
        return get_bitstamp(symbol)
    return get_yahoo(symbol)


def ema(values, period):
    k = 2 / (period + 1)
    out = [values[0]]
    for v in values[1:]:
        out.append(v * k + out[-1] * (1 - k))
    return out


def ist_time(ts):
    return datetime.fromtimestamp(ts, tz=IST).strftime("%d %b %H:%M")


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


state = load_state()

for name, (source, symbol) in SYMBOLS.items():
    try:
        candles = get_candles(source, symbol)
        if len(candles) < 60:
            print(name, "not enough candles")
            continue
        times = [c[0] for c in candles]
        closes = [c[1] for c in candles]
        fast = ema(closes, FAST)
        slow = ema(closes, SLOW)
    except Exception as e:
        print("Could not get data for", name, e)
        continue

    print(name, "last candle", ist_time(times[-1] + 300), "IST | close",
          round(closes[-1], 2), "| EMA", FAST, round(fast[-1], 2),
          "| EMA", SLOW, round(slow[-1], 2))

    st = state.get(name)
    if not isinstance(st, dict):
        st = {}
    checked = st.get("checked")
    warned = st.get("warned", "")

    if isinstance(checked, int):
        todo = [i for i in range(1, len(times)) if times[i] > checked]
        todo = todo[-MAX_LOOKBACK:]
    else:
        todo = list(range(max(1, len(times) - 3), len(times)))

    # 1) real crossovers (also catches any that were missed)
    for i in todo:
        up = fast[i - 1] <= slow[i - 1] and fast[i] > slow[i]
        down = fast[i - 1] >= slow[i - 1] and fast[i] < slow[i]
        if up or down:
            if up:
                msg = f"🟢 {name}: EMA {FAST} crossed ABOVE EMA {SLOW} (bullish)"
            else:
                msg = f"🔴 {name}: EMA {FAST} crossed BELOW EMA {SLOW} (bearish)"
            msg += f"\nPrice: {closes[i]:.2f}\n5m candle closed: {ist_time(times[i] + 300)} IST"
            send(msg)
            warned = ""

    # 2) early warning, only on the newest closed candle
    gap = fast[-1] - slow[-1]
    prev = fast[-2] - slow[-2]
    direction = ""
    if gap * prev > 0 and abs(gap) < abs(prev):
        candles_left = abs(gap) / (abs(prev) - abs(gap))
        if candles_left <= WARN_CANDLES:
            direction = "ABOVE" if gap < 0 else "BELOW"

    if direction and direction != warned:
        send(f"⚠️ {name}: EMA {FAST} may cross {direction} EMA {SLOW} soon "
             f"(about {candles_left * 5:.0f} min)\nPrice: {closes[-1]:.2f}")
        warned = direction
    elif not direction:
        warned = ""

    state[name] = {"checked": times[-1], "warned": warned}

with open(STATE_FILE, "w") as f:
    json.dump(state, f)
