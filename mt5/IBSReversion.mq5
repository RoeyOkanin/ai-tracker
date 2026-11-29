//+------------------------------------------------------------------+
//| IBSReversion.mq5  v0.10 (TESTER BUILD - not for a live account)  |
//| Daily IBS mean reversion on FTMO US100.cash (research:           |
//| ai-tracker scripts/prop2, data/prop2/results_second.txt).        |
//|                                                                  |
//| Rules (New York time, regular session 09:30-16:00):              |
//|  * IBS = (close 16:00 - session low) / (session high - low),     |
//|    from the M5 bars 09:30..15:55 of today.                       |
//|  * At 16:05: if IBS < InpIbsMax, today is not Friday and not an  |
//|    early-close day -> buy Notional / price lots.                 |
//|  * Exit: next NY trading day at 16:10 (Friday entries never).    |
//|  * Server-side stop InpStopPct below entry (gap backstop only).  |
//| Purpose of v0.10: MT5 Strategy Tester check on FTMO data, alone. |
//| The live version must share the daily-loss guard with v2.04.     |
//+------------------------------------------------------------------+
#property copyright "ai-tracker"
#property version   "0.10"
#include <Trade\Trade.mqh>

input double InpNotional      = 70000;  // $ notional per trade (70,000 on a 100K account)
input double InpIbsMax        = 0.25;   // buy when IBS is below this
input int    InpEntryHHMM     = 1605;   // NY entry time
input int    InpExitHHMM      = 1610;   // NY exit time on the next trading day
input double InpStopPct       = 4.0;    // server-side stop, % below entry
input int    InpServerMinusNY = 7;      // server time minus New York time, hours (FTMO: 7 all year)
input long   InpMagic         = 26112901;

CTrade trade;
int g_lastEntryDay = 0, g_lastExitDay = 0;

// FTMO MT5 server time = New York + 7 h all year (it switches DST on US dates; verified 14.11 for v2.04)
datetime ToNY(datetime srv) { return srv - InpServerMinusNY * 3600; }
int NyKey(datetime ny) { MqlDateTime t; TimeToStruct(ny, t); return t.year * 10000 + t.mon * 100 + t.day; }
int NyHHMM(datetime ny) { MqlDateTime t; TimeToStruct(ny, t); return t.hour * 100 + t.min; }
int NyDow(datetime ny) { MqlDateTime t; TimeToStruct(ny, t); return t.day_of_week; }

bool HasPosition(ulong &ticket)
{
   for(int i = PositionsTotal() - 1; i >= 0; i--)
   {
      ulong tk = PositionGetTicket(i);
      if(tk == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      ticket = tk; return true;
   }
   return false;
}

// session stats of today's 09:30..15:55 M5 bars (bar open times in NY). false if incomplete.
bool Session(int key, double &hi, double &lo, double &cl)
{
   MqlRates r[]; ArraySetAsSeries(r, true);
   int n = CopyRates(_Symbol, PERIOD_M5, 0, 200, r);
   if(n <= 0) return false;
   hi = -1; lo = 1e18; cl = 0; int cnt = 0; datetime lastBar = 0;
   for(int i = 0; i < n; i++)
   {
      datetime ny = ToNY(r[i].time);
      if(NyKey(ny) != key) continue;
      int hm = NyHHMM(ny);
      if(hm < 930 || hm > 1555) continue;
      cnt++;
      hi = MathMax(hi, r[i].high); lo = MathMin(lo, r[i].low);
      if(r[i].time > lastBar) { lastBar = r[i].time; cl = r[i].close; }
   }
   if(cnt < 70) return false;                       // 78 bars on a full day; short/half days are skipped
   if(NyHHMM(ToNY(lastBar)) != 1555) return false;
   return hi > lo && cl > 0;
}

int OnInit()
{
   trade.SetExpertMagicNumber(InpMagic);
   EventSetTimer(5);
   PrintFormat("[IBS] v0.10 start %s magic=%I64d", _Symbol, InpMagic);
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason) { EventKillTimer(); }
void OnTick() { Step(); }
void OnTimer() { Step(); }

void Step()
{
   datetime ny = ToNY(TimeCurrent());
   int key = NyKey(ny), hm = NyHHMM(ny), dow = NyDow(ny);
   ulong tk = 0;
   bool has = HasPosition(tk);
   // exit: any position opened on an earlier NY day, at/after the exit time (or at once on a weekend/stale day)
   if(has && g_lastExitDay != key)
   {
      datetime openNy = ToNY((datetime)PositionGetInteger(POSITION_TIME));
      if(NyKey(openNy) != key && hm >= InpExitHHMM)
      {
         if(trade.PositionClose(tk)) { g_lastExitDay = key; PrintFormat("[IBS] exit %d %.2f", key, SymbolInfoDouble(_Symbol, SYMBOL_BID)); }
         return;
      }
   }
   if(has || g_lastEntryDay == key) return;
   if(hm < InpEntryHHMM || hm > InpEntryHHMM + 20) return;
   if(dow == 5 || dow == 0 || dow == 6) return;     // no Friday entries (no weekend holding on FTMO funded)
   double hi, lo, cl;
   if(!Session(key, hi, lo, cl)) { g_lastEntryDay = key; PrintFormat("[IBS] %d no full session, skip", key); return; }
   double ibs = (cl - lo) / (hi - lo);
   g_lastEntryDay = key;
   if(ibs >= InpIbsMax) { PrintFormat("[IBS] %d ibs %.3f no trade", key, ibs); return; }
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double tv = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_VALUE), ts = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   double perPoint = tv / ts;                        // $ per 1.0 price move per lot (US100.cash: 1)
   double lots = InpNotional / (ask * perPoint);
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   lots = MathFloor(lots / step) * step;
   lots = MathMin(lots, SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX));
   if(lots < SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN)) return;
   double sl = NormalizeDouble(ask * (1 - InpStopPct / 100.0), (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS));
   if(trade.Buy(lots, _Symbol, 0, sl, 0, "IBS"))
      PrintFormat("[IBS] %d ibs %.3f BUY %.2f lots @ %.2f sl %.2f (hi %.2f lo %.2f cl %.2f)", key, ibs, lots, ask, sl, hi, lo, cl);
   else
      PrintFormat("[IBS] %d buy failed rc=%u", key, trade.ResultRetcode());
}
