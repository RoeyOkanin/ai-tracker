import pandas as pd
def load24(sym):
    d = pd.read_csv(f"/home/claude/ai-tracker/data/prop2/{sym}_15m.csv.gz", parse_dates=["ts"]).set_index("ts")
    return d
