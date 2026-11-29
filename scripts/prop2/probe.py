import sys, datetime as dt
sys.path.insert(0, "scripts/prop2")
import importlib.util
src = open("scripts/prop2/fetch_other.py").read().split("for s in SYMS:")[0]
exec(src)
for sym in ["XAUUSD", "EURUSD", "USDJPY", "DEUIDXEUR", "JPNIDXJPY", "USATECHIDXUSD"]:
    for d in [dt.date(2016, 3, 2), dt.date(2025, 3, 5)]:
        x = day(sym, d)
        print(sym, d, None if x is None else (len(x), x.iloc[[0, len(x)//2, -1]].to_dict("records"), x.index[0], x.index[-1]))
