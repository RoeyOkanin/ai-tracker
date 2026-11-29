"""Second-strategy research data (29.11.2026): 24h bars for gold, FX and non-US indices.

1) Dukascopy 1-minute BID candles (one LZMA .bi5 file per UTC day), resampled to 15-minute bars.
   Prices are stored raw (integer points); the analysis scales them.
2) yfinance daily history for futures / FX / indices (long-run checks).
Runs on GitHub Actions because the research container cannot reach these hosts.
"""
import lzma, struct, pathlib, datetime as dt, time, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd, requests

OUT = pathlib.Path(__file__).resolve().parents[2] / "data" / "prop2"
OUT.mkdir(parents=True, exist_ok=True)
SYMS = ["XAUUSD", "EURUSD", "USDJPY", "GBPUSD", "AUDUSD", "XAGUSD",
        "DEUIDXEUR", "JPNIDXJPY", "USATECHIDXUSD", "USA500IDXUSD", "GBRIDXGBP", "LIGHTCMDUSD"]
START = dt.date(2016, 1, 1)
S = requests.Session()


def day(sym, d):
    url = f"https://datafeed.dukascopy.com/datafeed/{sym}/{d.year}/{d.month-1:02d}/{d.day:02d}/BID_candles_min_1.bi5"
    for k in range(5):
        try:
            r = S.get(url, timeout=30)
            if r.status_code == 404:
                return None
            if r.status_code != 200:
                time.sleep(1 + k * 2); continue
            if not r.content:
                return None
            raw = lzma.decompress(r.content)
            n = len(raw) // 24
            a = np.frombuffer(raw[:n * 24], dtype=np.dtype([("t", ">i4"), ("o", ">i4"), ("c", ">i4"),
                                                          ("l", ">i4"), ("h", ">i4"), ("v", ">f4")]))
            df = pd.DataFrame({k: a[k].astype("<i8") for k in "ohlc"})
            df["v"] = a["v"].astype("<f8")
            df.index = pd.Timestamp(d, tz="UTC") + pd.to_timedelta(a["t"], unit="s")
            return df[df.v > 0]
        except Exception as e:
            time.sleep(1 + k * 2)
    print("FAIL", sym, d, flush=True)
    return None


def fetch(sym):
    f = OUT / f"{sym}_15m.csv.gz"
    if f.exists():
        return
    days = [START + dt.timedelta(i) for i in range((dt.date.today() - START).days)]
    days = [d for d in days if d.weekday() != 5]
    t0 = time.time()
    with ThreadPoolExecutor(12) as ex:
        parts = [p for p in ex.map(lambda d: day(sym, d), days) if p is not None and len(p)]
    if not parts:
        print(sym, "no data"); return
    m = pd.concat(parts).sort_index()
    b = m.resample("15min").agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna()
    b.index.name = "ts"
    b.to_csv(f)
    print(sym, len(b), b.index[0], b.index[-1], f"{time.time()-t0:.0f}s", flush=True)


def yfdaily():
    import yfinance as yf
    T = ["GC=F", "SI=F", "CL=F", "HG=F", "ZN=F", "ZB=F", "6E=F", "6J=F", "6B=F", "6A=F", "NQ=F", "ES=F", "YM=F",
         "RTY=F", "^GDAXI", "^N225", "^FTSE", "^STOXX50E", "^NDX", "^GSPC", "^VIX", "DX-Y.NYB", "EURUSD=X",
         "JPY=X", "GBPUSD=X", "AUDUSD=X", "BTC-USD", "TLT", "GLD", "QQQ", "SPY"]
    d = yf.download(T, start="1999-01-01", interval="1d", progress=False, auto_adjust=False, group_by="ticker")
    rows = []
    for t in T:
        try:
            x = d[t][["Open", "High", "Low", "Close"]].dropna()
            x["sym"] = t
            rows.append(x)
        except Exception as e:
            print("yf miss", t, e)
    pd.concat(rows).to_csv(OUT / "daily_yf.csv.gz")
    print("yf daily ok", sum(len(r) for r in rows))


if __name__ == "__main__":
    arg = sys.argv[1]
    if arg == "YF":
        yfdaily()
    elif arg == "YF1H":
        import yfinance as yf
        for t in ["^N225", "GC=F", "NQ=F", "^GDAXI", "NKD=F"]:
            x = yf.download(t, interval="1h", period="730d", progress=False, auto_adjust=False)
            if isinstance(x.columns, pd.MultiIndex):
                x.columns = x.columns.get_level_values(0)
            x.to_csv(OUT / f"yf1h_{t.replace('^','').replace('=F','F')}.csv.gz")
            print(t, len(x), x.index[0] if len(x) else None)
    else:
        x = day(arg, dt.date(2025, 3, 5))
        print("probe", arg, None if x is None else (len(x), x.head(2).to_dict("records")), flush=True)
        fetch(arg)
