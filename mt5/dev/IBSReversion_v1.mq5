//+------------------------------------------------------------------+
//| IBSReversion.mq5                                                 |
//| Daily IBS mean reversion on FTMO US100.cash, designed to run on  |
//| the SAME account as IntradayMomentum v2.05 (research: ai-tracker |
//| scripts/prop2, data/prop2/results_second.txt).                   |
//|                                                                  |
//| Rules (New York time, NYSE regular session 09:30-16:00):         |
//|  * IBS = (close - low) / (high - low) of today's M5 bars         |
//|    09:30..15:55 (close = close of the 15:55 bar = 16:00 price).  |
//|  * 16:05: buy if IBS < IbsMax, today is a full session and the   |
//|    next calendar day is a full session too (so never Friday, no  |
//|    weekend or holiday holding, nothing before an early close).   |
//|  * Exit: next session day at 16:10. If that day is a signal day  |
//|    again, the position is sold at 16:05 and bought again at once |
//|    (a new trade with its own stop): the loss or gain is realized |
//|    in today's FTMO day, so tomorrow's daily limit starts fresh   |
//|    and the other EA keeps its stop room (holding it on would     |
//|    carry today's floating loss into tomorrow's daily limit).     |
//|  * Size: Notional / price (constant notional), funded buffer     |
//|    scaling like v2.04.                                           |
//| Shared risk with IntradayMomentum on the same account:           |
//|  * Same equity guard: equity <= FTMO day start - DailyGuardPct   |
//|    of initial, or <= max-loss floor + 0.5%: close and no entry   |
//|    that NY day. Both EAs check every second, so the guard works  |
//|    for the whole account.                                        |
//|  * Server-side stop: at most MaxStopPct below the entry, and     |
//|    never more loss than the room left to the daily guard and the |
//|    floor AFTER subtracting what every other open position can    |
//|    still lose down to its own stop. Re-checked at once when the  |
//|    balance, the number of positions or another stop changes (the |
//|    other EA opened, closed, slipped past its stop or moved it),  |
//|    and every minute: tightened at any time (never more than $1   |
//|    over the shared room); widened back toward MaxStopPct (new    |
//|    FTMO day after a bad day) only outside 09:25-16:05 NY, when   |
//|    IntradayMomentum never opens a position, so both never size a |
//|    stop on the same room at the same moment.                     |
//|  * Overnight swap is charged at the rollover (server midnight,   |
//|    17:00 NY) while the CFD is closed and no stop can be moved:   |
//|    until then the stop keeps SwapReservePct of the position      |
//|    value (0.10% = 3 nights at 12%/yr) of the room for it.        |
//|  * IntradayMomentum has priority: it publishes the stop it would  |
//|    have alone (global variable SHARED_<login>_WANTSL_<magic>),   |
//|    and this EA counts the other position with that stop. So its  |
//|    own stop is tightened (or the position closed) at once to     |
//|    leave the other EA the room it would have alone; that stop    |
//|    then widens into the freed room.                              |
//|  * FTMO day start = balance at 00:00 CE(S)T (FTMO 2-Step rule,   |
//|    floating P/L does not move it).                               |
//|  * Profit target: same rule as v2.04, but "done" only once the   |
//|    whole account is flat (the other EA's close can still move    |
//|    the balance).                                                 |
//|  * Separate magic number, own request budget (200/day).          |
//| v1.00 (2026-11-29): first version.                               |
//+------------------------------------------------------------------+
#property copyright "ai-tracker"
#property version   "1.00"

#include <Trade\Trade.mqh>

//--- sizing
input double InpNotional        = 70000;  // $ notional per trade at full size (70,000 on a 100K account)
input bool   InpBufferScaling   = false;  // funded mode: shrink size as balance nears the max-loss floor
input double InpMinBufferScale  = 0.25;   // smallest buffer multiplier
//--- strategy
input double InpIbsMax          = 0.25;   // buy when IBS is below this
input int    InpEntryHHMM       = 1605;   // NY time of the entry decision (after the 16:00 close)
input int    InpEntryLastHHMM   = 1620;   // no entry after this NY time (retries end here)
input int    InpExitHHMM        = 1610;   // NY time to sell on the next session day
input double InpMaxStopPct      = 4.0;    // server-side stop at most this % below entry (gap backstop)
input double InpMinStopPct      = 1.0;    // no entry if the room to FTMO limits allows a stop tighter than this %
input double InpSwapReservePct  = 0.10;   // room kept for the overnight swap until it is charged (% of the position value; 0.10 = 3 nights at 12%/yr)
//--- account / FTMO limits (same values as IntradayMomentum)
input double InpInitialBalance  = 100000; // account starting balance
input double InpMaxLossPct      = 10.0;   // FTMO max loss % of initial (floor)
input double InpDailyGuardPct   = 4.5;    // close + no entry today if equity falls this % of initial below the FTMO day-start balance
input double InpTargetPct       = 10.0;   // profit target % of initial: phase 1 = 10, phase 2 = 5, funded = 0 (off)
input double InpTargetBufferPct = 0.10;   // close at target + this % of initial (FTMO needs the CLOSED balance >= target)
//--- calendar / safety
input bool   InpUseUsCalendar     = true; // NYSE holidays and early-close days
input string InpExtraClosedDays   = "";   // extra no-trade NY dates yyyymmdd, comma separated (unscheduled market closures)
input int    InpMaxRequestsPerDay = 200;  // cap on this EA's trade requests per NY day (FTMO: 2,000 for the account)
input bool   InpCheckSymbol       = true; // refuse to run unless the chart symbol contains "US100"
//--- time zone (server -> New York)
input bool   InpAutoServerOffset   = true; // live: detect server UTC offset; tester: uses the manual values below
input int    InpServerWinterOffset = 2;    // server UTC offset in winter (FTMO MT5 is usually 2)
input int    InpServerDstRule      = 2;    // server summer time: 2 = US dates (FTMO, verified), 1 = EU dates, 0 = none
//--- misc
input long   InpMagic           = 26112901; // must differ from IntradayMomentum's (26111401)
input bool   InpLogCsv          = true;     // write decisions to MQL5/Files/IBSReversion_log.csv

#define RC_REQUOTE         10004
#define RC_REJECT          10006
#define RC_PLACED          10008
#define RC_DONE            10009
#define RC_DONE_PARTIAL    10010
#define RC_TIMEOUT         10012
#define RC_INVALID_VOLUME  10014
#define RC_INVALID_PRICE   10015
#define RC_INVALID_STOPS   10016
#define RC_TRADE_DISABLED  10017
#define RC_MARKET_CLOSED   10018
#define RC_NO_MONEY        10019
#define RC_PRICE_CHANGED   10020
#define RC_PRICE_OFF       10021
#define RC_CLIENT_NO_ALGO  10027
#define RC_NO_CONNECTION   10031
#define RC_LIMIT_VOLUME    10034

CTrade trade;

int      g_winterOffset  = 2;
bool     g_offsetOk      = false;
bool     g_targetDone    = false;
bool     g_targetClosing = false;
int      g_anchorDay     = 0;
double   g_anchor        = 0.0;
int      g_guardDay      = 0;
bool     g_closePending  = false; // exit due and not done yet: retry with backoff
datetime g_closeFailAt   = 0;
int      g_closeFails    = 0;
bool     g_waitTick      = false;
bool     g_inTick        = false;
int      g_reqDay        = 0;
int      g_reqCount      = 0;
bool     g_reqWarned     = false;
int      g_entryDoneDay  = 0;     // NY day whose entry decision is final (taken, skipped or given up)
datetime g_lastOpenTry   = 0;
int      g_sessLogDay    = 0;     // "session incomplete" is logged once per day
datetime g_dupLogAt      = 0;
datetime g_lastRiskCheck = 0;
double   g_lastRoomBal   = 0;     // balance, number of positions and other stops at the last stop check:
int      g_lastRoomNPos  = -1;    // a change triggers the next check at once
double   g_lastRoomSig   = 0;
datetime g_noRoomLogAt   = 0;     // "no room" is logged at most every 30 s while the close is retried
int      g_extraDays[];
bool     g_ready         = false; // account loaded after a (re)start, see AccountReady()
datetime g_readySince    = 0;     // local time since when connection, login and balance look valid
long     g_login         = 0;     // account the current state belongs to

//+------------------------------------------------------------------+
//| calendar helpers                                                 |
//+------------------------------------------------------------------+
datetime MakeTime(int y, int mo, int d, int h = 0, int mi = 0)
  {
   MqlDateTime s;
   ZeroMemory(s);
   s.year = y; s.mon = mo; s.day = d; s.hour = h; s.min = mi; s.sec = 0;
   return StructToTime(s);
  }

int DowOf(datetime t) { MqlDateTime s; TimeToStruct(t, s); return s.day_of_week; }

// day of month of the n-th Sunday (n>=1)
int NthSunday(int y, int mo, int n)
  {
   int dow = DowOf(MakeTime(y, mo, 1));
   int first = 1 + (7 - dow) % 7;
   return first + 7 * (n - 1);
  }

int LastSunday(int y, int mo)
  {
   datetime nextFirst = (mo == 12) ? MakeTime(y + 1, 1, 1) : MakeTime(y, mo + 1, 1);
   datetime last = nextFirst - 86400;
   MqlDateTime s; TimeToStruct(last, s);
   return s.day - s.day_of_week;
  }

bool UsDst(datetime utc)
  {
   MqlDateTime s; TimeToStruct(utc, s);
   datetime start = MakeTime(s.year, 3, NthSunday(s.year, 3, 2), 7);   // 02:00 EST
   datetime end   = MakeTime(s.year, 11, NthSunday(s.year, 11, 1), 6); // 02:00 EDT
   return (utc >= start && utc < end);
  }

bool EuDst(datetime utc)
  {
   MqlDateTime s; TimeToStruct(utc, s);
   datetime start = MakeTime(s.year, 3, LastSunday(s.year, 3), 1);
   datetime end   = MakeTime(s.year, 10, LastSunday(s.year, 10), 1);
   return (utc >= start && utc < end);
  }

bool ServerDst(datetime utc)
  {
   if(InpServerDstRule == 2) return UsDst(utc);
   if(InpServerDstRule == 1) return EuDst(utc);
   return false;
  }

datetime ServerToUtc(datetime t)
  {
   datetime utc = t - g_winterOffset * 3600;
   int off = g_winterOffset + (ServerDst(utc) ? 1 : 0);
   return t - off * 3600;
  }

datetime UtcToServer(datetime utc) { return utc + (g_winterOffset + (ServerDst(utc) ? 1 : 0)) * 3600; }

datetime ServerToNy(datetime t)
  {
   datetime utc = ServerToUtc(t);
   return utc + (UsDst(utc) ? -4 : -5) * 3600;
  }

int DayKey(datetime ny) { MqlDateTime s; TimeToStruct(ny, s); return s.year * 10000 + s.mon * 100 + s.day; }
int MinOfDay(datetime ny) { MqlDateTime s; TimeToStruct(ny, s); return s.hour * 60 + s.min; }
int SlotOf(int minuteOfDay) { if(minuteOfDay < 570 || minuteOfDay >= 960) return -1; return (minuteOfDay - 570) / 5; }

// FTMO resets the daily loss at 00:00 CE(S)T (Prague: UTC+1, UTC+2 in EU summer time)
int PragueDayKey(datetime srv)
  {
   datetime utc = ServerToUtc(srv);
   return DayKey(utc + (EuDst(utc) ? 2 : 1) * 3600);
  }

//+------------------------------------------------------------------+
//| NYSE calendar (rules checked against 2016-2026 QQQ sessions)     |
//+------------------------------------------------------------------+
datetime KeyToTime(int key) { return MakeTime(key / 10000, (key / 100) % 100, key % 100); }
int DowYmd(int y, int mo, int d) { return DowOf(MakeTime(y, mo, d)); }
int DaysInMonth(int y, int mo)
  {
   datetime a = MakeTime(y, mo, 1);
   datetime b = (mo == 12) ? MakeTime(y + 1, 1, 1) : MakeTime(y, mo + 1, 1);
   return (int)((b - a) / 86400);
  }
// day of month of the n-th weekday wd (0 = Sunday .. 6 = Saturday)
int NthWeekday(int y, int mo, int wd, int n) { return 1 + (wd - DowYmd(y, mo, 1) + 7) % 7 + 7 * (n - 1); }
int LastWeekday(int y, int mo, int wd) { int last = DaysInMonth(y, mo); return last - (DowYmd(y, mo, last) - wd + 7) % 7; }
// fixed-date holiday moved to Friday (Saturday) or Monday (Sunday)
int ObservedKey(int y, int mo, int d)
  {
   datetime t = MakeTime(y, mo, d);
   int w = DowOf(t);
   if(w == 6) t -= 86400;
   else if(w == 0) t += 86400;
   return DayKey(t);
  }
int GoodFridayKey(int y)
  {
   int a = y % 19, b = y / 100, c = y % 100, d = b / 4, e = b % 4, f = (b + 8) / 25, g = (b - f + 1) / 3;
   int h = (19 * a + b - d - g + 15) % 30, i = c / 4, k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7;
   int m = (a + 11 * h + 22 * l) / 451;
   int mo = (h + l - 7 * m + 114) / 31, da = ((h + l - 7 * m + 114) % 31) + 1;
   return DayKey(MakeTime(y, mo, da) - 2 * 86400);
  }
bool IsNyseHoliday(int key)
  {
   int y = key / 10000;
   int w1 = DowYmd(y, 1, 1);
   if(w1 != 6 && key == (w1 == 0 ? y * 10000 + 102 : y * 10000 + 101)) return true; // New Year (no holiday when Jan 1 is a Saturday)
   if(key == y * 10000 + 100 + NthWeekday(y, 1, 1, 3)) return true;               // Martin Luther King Jr. Day
   if(key == y * 10000 + 200 + NthWeekday(y, 2, 1, 3)) return true;               // Washington's Birthday
   if(key == GoodFridayKey(y)) return true;                                       // Good Friday
   if(key == y * 10000 + 500 + LastWeekday(y, 5, 1)) return true;                 // Memorial Day
   if(y >= 2022 && key == ObservedKey(y, 6, 19)) return true;                     // Juneteenth
   if(key == ObservedKey(y, 7, 4)) return true;                                   // Independence Day
   if(key == y * 10000 + 900 + NthWeekday(y, 9, 1, 1)) return true;               // Labor Day
   if(key == y * 10000 + 1100 + NthWeekday(y, 11, 4, 4)) return true;             // Thanksgiving
   if(key == ObservedKey(y, 12, 25)) return true;                                 // Christmas
   return false;
  }
// NYSE closes 13:00 NY (US100.cash 13:15): day after Thanksgiving, Dec 24 and Jul 3 when Mon-Thu
bool IsEarlyClose(int key)
  {
   int y = key / 10000;
   if(key == y * 10000 + 1100 + NthWeekday(y, 11, 4, 4) + 1) return true;
   int w = DowYmd(y, 12, 24);
   if(key == y * 10000 + 1224 && w >= 1 && w <= 4) return true;
   w = DowYmd(y, 7, 3);
   if(key == y * 10000 + 703 && w >= 1 && w <= 4) return true;
   return false;
  }
bool IsExtraClosed(int key)
  {
   for(int i = 0; i < ArraySize(g_extraDays); i++)
      if(g_extraDays[i] == key) return true;
   return false;
  }
// no trading at all that day (CME closed too): weekend, New Year, Good Friday, Christmas
bool IsFullClosure(int key)
  {
   int y = key / 10000;
   int w = DowOf(KeyToTime(key));
   if(w == 0 || w == 6) return true;
   if(key == y * 10000 + 101 || (DowYmd(y, 1, 1) == 0 && key == y * 10000 + 102)) return true;
   if(key == GoodFridayKey(y)) return true;
   if(key == ObservedKey(y, 12, 25)) return true;
   return false;
  }
// 0 = no trading (weekend, holiday, extra closed day), 1 = regular session, 2 = early close
int DayType(int key)
  {
   int w = DowOf(KeyToTime(key));
   if(w == 0 || w == 6) return 0;
   if(IsExtraClosed(key)) return 0;
   if(!InpUseUsCalendar) return 1;
   if(IsNyseHoliday(key)) return 0;
   if(IsEarlyClose(key)) return 2;
   return 1;
  }
int NextDayKey(int key) { return DayKey(KeyToTime(key) + 86400); }
// previous NYSE session day (not a weekend, NYSE holiday or extra closed day)
int PrevSessionKey(int key)
  {
   int k = key;
   for(int i = 0; i < 14; i++)
     {
      k = DayKey(KeyToTime(k) - 86400);
      int w = DowOf(KeyToTime(k));
      if(w != 0 && w != 6 && !IsNyseHoliday(k) && !IsExtraClosed(k)) return k;
     }
   return 0;
  }

//+------------------------------------------------------------------+
//| logging                                                          |
//+------------------------------------------------------------------+
void LogRow(string what, datetime ny, double price, double up, double lo, double vwap, double lots)   // up=ibs, lo=high, vwap=low
  {
   PrintFormat("[IBS] %s %s px=%.2f ibs=%.3f hi=%.2f lo=%.2f lots=%.2f",
               what, TimeToString(ny, TIME_DATE | TIME_MINUTES), price, up, lo, vwap, lots);
   if(!InpLogCsv) return;
   int h = FileOpen("IBSReversion_log.csv", FILE_READ | FILE_WRITE | FILE_CSV | FILE_ANSI | FILE_SHARE_READ, ',');
   if(h == INVALID_HANDLE) return;
   FileSeek(h, 0, SEEK_END);
   FileWrite(h, TimeToString(ny, TIME_DATE | TIME_MINUTES), what, DoubleToString(price, 2), DoubleToString(up, 2),
             DoubleToString(lo, 2), DoubleToString(vwap, 2), DoubleToString(lots, 2),
             DoubleToString(AccountInfoDouble(ACCOUNT_EQUITY), 2));
   FileClose(h);
  }

//+------------------------------------------------------------------+
//| terminal global variables (survive restarts), per account        |
//+------------------------------------------------------------------+
string GvName(string what)
  {
   return "IBS_" + IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN)) + "_" + IntegerToString(InpMagic) + "_" + what;
  }

void GvSave(string what, double v)
  {
   GlobalVariableSet(GvName(what), v);
   GlobalVariablesFlush();
  }

double GvGet(string what, double def)
  {
   string n = GvName(what);
   if(!GlobalVariableCheck(n)) return def;
   return GlobalVariableGet(n);
  }

//+------------------------------------------------------------------+
//| positions and requests                                           |
//+------------------------------------------------------------------+
// number of this EA's positions; `oldest` = ticket of the one opened first
int OwnPositions(ulong &oldest)
  {
   int n = 0; datetime ot = 0; oldest = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong tk = PositionGetTicket(i);
      if(tk == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      datetime t = (datetime)PositionGetInteger(POSITION_TIME);
      n++;
      if(oldest == 0 || t < ot || (t == ot && tk < oldest)) { oldest = tk; ot = t; }
     }
   return n;
  }
bool HasPosition() { ulong o; return OwnPositions(o) > 0; }

bool ReqBudget()
  {
   if(g_reqCount < InpMaxRequestsPerDay) return true;
   if(!g_reqWarned)
     {
      PrintFormat("[IBS] STOP: %d trade requests today (cap %d). No more requests until the next NY day.", g_reqCount, InpMaxRequestsPerDay);
      g_reqWarned = true;
     }
   return false;
  }
bool ClientSideReject(uint rc) { return rc == RC_CLIENT_NO_ALGO || rc == RC_NO_CONNECTION; }
int CloseRetryDelay()
  {
   int d = 5;
   for(int i = 1; i < g_closeFails && d < 60; i++) d *= 2;
   return MathMin(d, 60);
  }

// close this EA's positions (except `keep`); true only if all closes went through
bool CloseAllSafe(string why, ulong keep = 0)
  {
   datetime now = TimeTradeServer();
   if(g_waitTick && !g_inTick) return false;
   if(g_closeFails > 0 && now - g_closeFailAt < CloseRetryDelay()) return false;
   bool ok = true;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong tk = PositionGetTicket(i);
      if(tk == 0) continue;
      if(PositionGetString(POSITION_SYMBOL) != _Symbol) continue;
      if(PositionGetInteger(POSITION_MAGIC) != InpMagic) continue;
      if(keep != 0 && tk == keep) continue;
      if(!ReqBudget()) { ok = false; break; }
      g_reqCount++;
      if(!trade.PositionClose(tk))
        {
         uint rc = trade.ResultRetcode();
         if(ClientSideReject(rc)) g_reqCount--;
         PrintFormat("[IBS] close failed (%s): %u %s", why, rc, trade.ResultRetcodeDescription());
         if(rc == RC_MARKET_CLOSED || rc == RC_TRADE_DISABLED || rc == RC_NO_CONNECTION || rc == RC_CLIENT_NO_ALGO)
            g_waitTick = true;
         ok = false;
        }
     }
   if(ok) { g_waitTick = false; g_closeFails = 0; g_closeFailAt = 0; }
   else { g_closeFails++; g_closeFailAt = now; }
   return ok;
  }

void CloseDuplicates()
  {
   ulong keep = 0;
   int n = OwnPositions(keep);
   if(n < 2) return;
   datetime now = TimeTradeServer();
   if(now - g_dupLogAt >= 60)
     {
      g_dupLogAt = now;
      PrintFormat("[IBS] DUPLICATE POSITION: %d positions open (an order was executed late). Keeping the oldest, closing the rest.", n);
     }
   CloseAllSafe("duplicate position", keep);
  }

double MoneyPerPointPerLot(string sym)
  {
   double tv = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE);
   double ts = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE);
   if(tv <= 0 || ts <= 0) return 0;
   return tv / ts;
  }

double NormalizeLots(double lots)
  {
   double step = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_STEP);
   double vmin = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MIN);
   double vmax = SymbolInfoDouble(_Symbol, SYMBOL_VOLUME_MAX);
   if(step <= 0) step = 0.01;
   lots = MathFloor(lots / step + 1e-9) * step;
   if(lots < vmin) return 0.0;
   if(vmax > 0 && lots > vmax) lots = vmax;
   return NormalizeDouble(lots, 2);
  }

//+------------------------------------------------------------------+
//| FTMO day-start balance (same as IntradayMomentum)                |
//+------------------------------------------------------------------+
double ClosedSincePragueMidnight(datetime srv)
  {
   datetime utc = ServerToUtc(srv);
   int off = EuDst(utc) ? 2 : 1;
   long loc = (long)utc + off * 3600;
   datetime midUtc = (datetime)(loc - loc % 86400 - off * 3600);
   datetime from = UtcToServer(midUtc);
   double sum = 0;
   if(HistorySelect(from, srv + 3600))
     {
      int n = HistoryDealsTotal();
      for(int i = 0; i < n; i++)
        {
         ulong tk = HistoryDealGetTicket(i);
         if(tk == 0) continue;
         long type = HistoryDealGetInteger(tk, DEAL_TYPE);
         if(type != DEAL_TYPE_BUY && type != DEAL_TYPE_SELL) continue;
         if((datetime)HistoryDealGetInteger(tk, DEAL_TIME) < from) continue;
         sum += HistoryDealGetDouble(tk, DEAL_PROFIT) + HistoryDealGetDouble(tk, DEAL_COMMISSION) + HistoryDealGetDouble(tk, DEAL_SWAP);
        }
     }
   return sum;
  }

double BalanceAtPragueMidnight(datetime srv) { return AccountInfoDouble(ACCOUNT_BALANCE) - ClosedSincePragueMidnight(srv); }

void UpdateAnchor()
  {
   int pk = PragueDayKey(TimeTradeServer());
   if(pk == g_anchorDay) return;
   string nd = GvName("anchorday"), nv = GvName("anchor");
   double hist = BalanceAtPragueMidnight(TimeTradeServer());
   if(GlobalVariableCheck(nd) && GlobalVariableCheck(nv) && (int)GlobalVariableGet(nd) == pk && GlobalVariableGet(nv) > 0)
     {
      g_anchor = MathMax(GlobalVariableGet(nv), hist);
      PrintFormat("[IBS] FTMO day %d: start balance %.2f (restored after restart)", pk, g_anchor);
     }
   else
     {
      g_anchor = hist;
      GvSave("anchor", g_anchor);
      GvSave("anchorday", pk);
      PrintFormat("[IBS] FTMO day %d: start balance %.2f", pk, g_anchor);
     }
   g_anchorDay = pk;
   g_lastRiskCheck = 0;                             // re-check the stop against the new day's limit at once
  }

void DetectOffset()
  {
   if(!TerminalInfoInteger(TERMINAL_CONNECTED)) return;
   long diff = (long)(TimeTradeServer() - TimeGMT());
   int cur = (int)MathRound(diff / 3600.0);
   int w = cur - (ServerDst(TimeGMT()) ? 1 : 0);
   if(w < -12 || w > 14) return;
   if(w != InpServerWinterOffset)
      PrintFormat("[IBS] WARNING: server winter offset detected UTC%+d, expected UTC%+d. Check the New York time printed below.", w, InpServerWinterOffset);
   g_winterOffset = w;
   g_offsetOk = true;
  }

//+------------------------------------------------------------------+
//| shared risk with the other EA on this account                    |
//+------------------------------------------------------------------+
// The stop another EA's position would have alone on the account, as that EA publishes it (IntradayMomentum
// v2.05: SHARED_<login>_WANTSL_<magic> for the position SHARED_<login>_WANTTK_<magic>), 0 = none published.
string SharedGv(string what, long magic) { return "SHARED_" + IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN)) + "_" + what + "_" + IntegerToString(magic); }
double WantedStop(ulong tk, long magic)
  {
   string ntk = SharedGv("WANTTK", magic), nsl = SharedGv("WANTSL", magic);
   if(!GlobalVariableCheck(ntk) || !GlobalVariableCheck(nsl)) return 0;
   if((ulong)GlobalVariableGet(ntk) != tk) return 0;
   return GlobalVariableGet(nsl);
  }

// What every OTHER open position on the account (other EAs, manual trades) can still lose from the current
// price down to its server-side stop, or down to the wider stop its EA wants (priority: room is made for it).
// A position without a stop counts with InpMaxStopPct of its notional.
double OtherRisk()
  {
   double risk = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong tk = PositionGetTicket(i);
      if(tk == 0) continue;
      string sym = PositionGetString(POSITION_SYMBOL);
      long magic = PositionGetInteger(POSITION_MAGIC);
      if(sym == _Symbol && magic == InpMagic) continue;
      double vol = PositionGetDouble(POSITION_VOLUME);
      double sl = PositionGetDouble(POSITION_SL);
      double cur = PositionGetDouble(POSITION_PRICE_CURRENT);
      double mpp = MoneyPerPointPerLot(sym);
      if(mpp <= 0) mpp = 1.0;
      bool buy = PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY;
      double dist;
      if(sl > 0) dist = buy ? cur - sl : sl - cur;
      else dist = cur * InpMaxStopPct / 100.0;
      double want = WantedStop(tk, magic);
      if(want > 0) dist = MathMax(dist, buy ? cur - want : want - cur);
      risk += MathMax(0.0, dist) * vol * mpp;
     }
   return risk;
  }

// Changes when another position on the account opens, closes, changes volume or moves its stop.
double OtherStopSig()
  {
   double sig = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      ulong tk = PositionGetTicket(i);
      if(tk == 0) continue;
      long magic = PositionGetInteger(POSITION_MAGIC);
      if(PositionGetString(POSITION_SYMBOL) == _Symbol && magic == InpMagic) continue;
      sig += (double)(tk % 1000003) * 1.0e-3 + PositionGetDouble(POSITION_SL) * 7.0 + PositionGetDouble(POSITION_VOLUME) * 13.0
             + WantedStop(tk, magic) * 3.0;
     }
   return sig;
  }

// Equity from the deal history: FTMO day-start balance + today's closed deals + open P/L. Right after a close
// the terminal can still show the balance from before it; the stop room never uses more than this.
double SafeEquity()
  {
   double eq = AccountInfoDouble(ACCOUNT_EQUITY);
   if(g_anchor <= 0) return eq;
   double open = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(PositionGetTicket(i) == 0) continue;
      open += PositionGetDouble(POSITION_PROFIT) + PositionGetDouble(POSITION_SWAP);
     }
   double eqHist = g_anchor + ClosedSincePragueMidnight(TimeTradeServer()) + open;
   return MathMin(eq, eqHist);
  }

// $ the account may still lose before the daily guard + 0.25% (day start - 4.75% of initial) or the floor + 0.25%,
// after what the other open positions can still lose down to their stops
double RoomLeft()
  {
   double eq = SafeEquity();
   double floorBal = InpInitialBalance * (1.0 - InpMaxLossPct / 100.0);
   double room = eq - (g_anchor - (InpDailyGuardPct + 0.25) / 100.0 * InpInitialBalance);
   room = MathMin(room, eq - (floorBal + 0.0025 * InpInitialBalance));
   return room - OtherRisk();
  }

// Keeps this EA's server-side stop where a new entry would put it: InpMaxStopPct below the entry price, or
// tighter if the room left (after the other positions' risk) is smaller. The level does not move with the price
// (the position's own P/L is in the equity and in the distance to the stop alike); it changes at a new FTMO day,
// when the other EA opens or closes, with swap. Until its first rollover (server midnight) the room keeps
// InpSwapReservePct of the position value for the swap. Tightened at any time. Widened back toward the cap only outside
// 09:25-16:05 NY: IntradayMomentum never opens a position then, so the two never size a stop on the same room.
void CheckOwnStop(int nowMin)
  {
   ulong tk = 0;
   if(OwnPositions(tk) != 1) return;
   if(!PositionSelectByTicket(tk)) return;
   double vol = PositionGetDouble(POSITION_VOLUME);
   double sl = PositionGetDouble(POSITION_SL);
   double tp = PositionGetDouble(POSITION_TP);
   double openPx = PositionGetDouble(POSITION_PRICE_OPEN);
   datetime opened = (datetime)PositionGetInteger(POSITION_TIME);
   double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID);
   double mpp = MoneyPerPointPerLot(_Symbol);
   double tick = SymbolInfoDouble(_Symbol, SYMBOL_TRADE_TICK_SIZE);
   if(tick <= 0) tick = SymbolInfoDouble(_Symbol, SYMBOL_POINT);
   if(vol <= 0 || bid <= 0 || mpp <= 0 || openPx <= 0 || tick <= 0) return;
   double room = RoomLeft();
   datetime srvNow = TimeTradeServer();
   if(opened >= srvNow - srvNow % 86400) room -= InpSwapReservePct / 100.0 * vol * openPx * mpp;   // its first swap is still to come
   double target = MathMax(openPx * (1.0 - InpMaxStopPct / 100.0), bid - room / (vol * mpp));
   int digits = (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS);
   target = NormalizeDouble(MathCeil(target / tick - 1e-6) * tick, digits);   // rounded up: never looser than allowed
   bool tighten = (sl <= 0 || (target - sl) * vol * mpp > 1.0);   // more than $1 over the shared room
   bool widen = (sl > 0 && sl > target + 0.0005 * bid && (nowMin < 9 * 60 + 25 || nowMin >= 16 * 60 + 5));
   if(!tighten && !widen) return;
   double minDist = MathMax((double)SymbolInfoInteger(_Symbol, SYMBOL_TRADE_STOPS_LEVEL) * SymbolInfoDouble(_Symbol, SYMBOL_POINT), tick);
   if(target >= bid - minDist)
     {
      if(!tighten) return;
      datetime nowS = TimeTradeServer();
      if(nowS - g_noRoomLogAt >= 30)
        {
         g_noRoomLogAt = nowS;
         PrintFormat("[IBS] no room left to FTMO limits (room %.2f, day start %.2f, other positions %.2f with the stops their EAs want): closing", room, g_anchor, OtherRisk());
        }
      if(!CloseAllSafe("no room")) g_lastRiskCheck = 0;   // again on the next heartbeat (the close backoff applies)
      return;
     }
   if(!ReqBudget()) return;
   g_reqCount++;
   if(trade.PositionModify(tk, target, tp))
     {
      g_waitTick = false;
      PrintFormat("[IBS] stop %s %.2f -> %.2f (room %.2f, other positions %.2f with the stops their EAs want)", tighten ? "tightened" : "widened", sl, target, room, OtherRisk());
     }
   else
     {
      uint rc = trade.ResultRetcode();
      if(ClientSideReject(rc)) g_reqCount--;
      PrintFormat("[IBS] stop modify failed: %u %s", rc, trade.ResultRetcodeDescription());
      if(rc == RC_INVALID_STOPS && tighten) { if(!CloseAllSafe("stop too close")) g_lastRiskCheck = 0; }   // the price is already at the needed stop
      else
        {
         if(rc == RC_MARKET_CLOSED || rc == RC_TRADE_DISABLED || ClientSideReject(rc)) g_waitTick = true;   // and on a tick only
         g_lastRiskCheck = TimeTradeServer() - 50;                                                           // again in 10 s
        }
     }
  }

//+------------------------------------------------------------------+
//| strategy                                                         |
//+------------------------------------------------------------------+
// did this EA already open a position on NY day `key`? (deal history: survives restarts)
bool EnteredOn(int key)
  {
   datetime now = TimeTradeServer();
   if(!HistorySelect(now - 5 * 86400, now + 60)) return false;
   int n = HistoryDealsTotal();
   for(int i = 0; i < n; i++)
     {
      ulong tk = HistoryDealGetTicket(i);
      if(tk == 0) continue;
      if(HistoryDealGetInteger(tk, DEAL_MAGIC) != InpMagic) continue;
      if(HistoryDealGetInteger(tk, DEAL_ENTRY) != DEAL_ENTRY_IN) continue;
      if(DayKey(ServerToNy((datetime)HistoryDealGetInteger(tk, DEAL_TIME))) == key) return true;
     }
   return false;
  }

// today's regular session from M5 bars 09:30..15:55 (bar open times, NY). false unless all 78 bars are there.
bool SessionStats(int key, double &hi, double &lo, double &cl)
  {
   MqlRates r[];
   ArraySetAsSeries(r, false);
   datetime to = TimeTradeServer();
   int n = CopyRates(_Symbol, PERIOD_M5, to - 12 * 3600, to, r);
   if(n <= 0) return false;
   hi = 0; lo = 0; cl = 0;
   int cnt = 0; bool first = false, last = false;
   for(int i = 0; i < n; i++)
     {
      datetime ny = ServerToNy(r[i].time);
      if(DayKey(ny) != key) continue;
      int slot = SlotOf(MinOfDay(ny));
      if(slot < 0) continue;
      if(cnt == 0 || r[i].high > hi) hi = r[i].high;
      if(cnt == 0 || r[i].low < lo) lo = r[i].low;
      cnt++;
      if(slot == 0) first = true;
      if(slot == 77) { last = true; cl = r[i].close; }
     }
   if(!first || !last || cnt < 70)
     {
      if(g_sessLogDay != key)
        {
         g_sessLogDay = key;
         PrintFormat("[IBS] session %d incomplete in the M5 history (%d bars, 09:30 %s, 15:55 %s): trying again every 10 s until %d",
                     key, cnt, first ? "yes" : "no", last ? "yes" : "no", InpEntryLastHHMM);
        }
      return false;
     }
   return hi > lo && cl > 0;
  }

// 1 = opened, 0 = transient failure (retry), -1 = do not retry
int TryEntry(int key, datetime nyNow)
  {
   if(HasPosition()) return -1;
   double hi, lo, cl;
   if(!SessionStats(key, hi, lo, cl)) return 0;    // history may still be arriving: retry until InpEntryLastHHMM
   double ibs = (cl - lo) / (hi - lo);
   if(ibs >= InpIbsMax)
     {
      LogRow("NO TRADE", nyNow, cl, ibs, hi, lo, 0);
      return -1;
     }
   double ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
   double mpp = MoneyPerPointPerLot(_Symbol);
   if(ask <= 0 || mpp <= 0) { Print("[IBS] no price / tick value: no entry"); return 0; }
   double bufScale = 1.0;
   if(InpBufferScaling)
     {
      double floorBal = InpInitialBalance * (1.0 - InpMaxLossPct / 100.0);
      double buf = (AccountInfoDouble(ACCOUNT_BALANCE) - floorBal) / (InpInitialBalance * InpMaxLossPct / 100.0);
      bufScale = MathMax(InpMinBufferScale, MathMin(1.0, buf));
     }
   double lots = NormalizeLots(InpNotional * bufScale / (ask * mpp));
   if(lots <= 0) { Print("[IBS] size below the minimum volume: no entry"); return -1; }
   double margin = 0;
   if(OrderCalcMargin(ORDER_TYPE_BUY, _Symbol, lots, ask, margin) && margin > 0)
     {
      double freeM = AccountInfoDouble(ACCOUNT_MARGIN_FREE);
      if(margin > 0.8 * freeM)
        {
         double cut = NormalizeLots(lots * 0.8 * freeM / margin);
         PrintFormat("[IBS] margin cap: %.2f lots need %.2f margin, free %.2f -> %.2f lots", lots, margin, freeM, cut);
         lots = cut;
         if(lots <= 0) return -1;
        }
     }
   // server-side stop: at most InpMaxStopPct below, and never more loss than the room left (net of other positions).
   // The swap is charged at the rollover (server midnight, 17:00 NY) while the market is closed and the stop cannot be
   // moved: until then the stop leaves InpSwapReservePct of the position value for it.
   double room = RoomLeft() - InpSwapReservePct / 100.0 * lots * ask * mpp;
   double dist = MathMin(ask * InpMaxStopPct / 100.0, room / (lots * mpp));
   if(dist < ask * InpMinStopPct / 100.0)
     {
      PrintFormat("[IBS] room to FTMO limits %.2f allows only a %.2f%% stop (min %.2f%%): no entry", room, 100.0 * dist / ask, InpMinStopPct);
      return -1;
     }
   if(!ReqBudget()) return -1;
   if(!(bool)MQLInfoInteger(MQL_TESTER) && !TerminalInfoInteger(TERMINAL_CONNECTED))
     {
      Print("[IBS] terminal offline: entry not sent, trying again");
      return 0;
     }
   int digits = (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS);
   double sl = NormalizeDouble(ask - dist, digits);
   g_reqCount++;
   bool ok = trade.Buy(lots, _Symbol, 0, sl, 0, "IBS long");
   uint rc = trade.ResultRetcode();
   if(ok && (rc == RC_DONE || rc == RC_PLACED || rc == RC_DONE_PARTIAL))
     {
      LogRow("BUY", nyNow, ask, ibs, hi, lo, lots);
      PrintFormat("[IBS] stop %.2f (%.2f%%), room %.2f", sl, 100.0 * dist / ask, room);
      return 1;
     }
   if(ClientSideReject(rc)) g_reqCount--;
   PrintFormat("[IBS] open failed: %u %s", rc, trade.ResultRetcodeDescription());
   // retry (every 10 s until InpEntryLastHHMM) only when the answer says the order was certainly NOT executed
   if(rc == RC_REQUOTE || rc == RC_REJECT || rc == RC_INVALID_PRICE || rc == RC_PRICE_CHANGED || rc == RC_PRICE_OFF ||
      rc == RC_MARKET_CLOSED || ClientSideReject(rc))
      return 0;
   if(rc != RC_NO_MONEY && rc != RC_INVALID_VOLUME && rc != RC_INVALID_STOPS && rc != RC_TRADE_DISABLED &&
      rc != RC_MARKET_CLOSED && rc != RC_LIMIT_VOLUME)
      PrintFormat("[IBS] WARNING: outcome of the entry order is unknown (%u). No retry: if it is executed later, the position is managed as usual.", rc);
   return -1;
  }

// A position bought on the previous session day, and today is a signal day again: sell it now (16:05) and buy
// again at the next heartbeat, a new trade with its own stop. Selling realizes yesterday's trade in today's FTMO
// day, so tomorrow's daily limit starts from a balance that already contains it (held on, its floating loss would
// count against tomorrow's limit as well and leave the other EA almost no stop room).
// 2 = sold, buy again now; 0 = transient (retry); -1 = no new signal (sold at the exit time as planned)
int TryRoll(int key, datetime nyNow)
  {
   double hi, lo, cl;
   if(!SessionStats(key, hi, lo, cl)) return 0;
   double ibs = (cl - lo) / (hi - lo);
   if(ibs >= InpIbsMax)
     {
      LogRow("NO TRADE (position sold at the exit time)", nyNow, cl, ibs, hi, lo, 0);
      return -1;
     }
   LogRow("SIGNAL AGAIN: sell now, buy again", nyNow, cl, ibs, hi, lo, 0);
   if(CloseAllSafe("signal again")) return 2;
   return 0;
  }

void ResetState()
  {
   g_offsetOk = false; g_targetDone = false; g_targetClosing = false;
   g_anchorDay = 0; g_anchor = 0; g_guardDay = 0;
   g_closePending = false; g_closeFailAt = 0; g_closeFails = 0; g_waitTick = false; g_inTick = false;
   g_entryDoneDay = 0; g_lastOpenTry = 0; g_dupLogAt = 0; g_lastRiskCheck = 0; g_sessLogDay = 0;
   g_lastRoomBal = 0; g_lastRoomNPos = -1; g_lastRoomSig = 0; g_noRoomLogAt = 0;
   g_ready = false; g_readySince = 0; g_login = 0;
  }

bool AccountReady()
  {
   long login = AccountInfoInteger(ACCOUNT_LOGIN);
   if(g_ready)
     {
      if(login == g_login && AccountInfoDouble(ACCOUNT_BALANCE) > 0 && AccountInfoDouble(ACCOUNT_EQUITY) > 0) return true;
      if(login <= 0 || login == g_login) return false;
      PrintFormat("[IBS] account changed %I64d -> %I64d: state reset, waiting for the new account", g_login, login);
      ResetState();
     }
   bool tester = (bool)MQLInfoInteger(MQL_TESTER);
   bool ok = tester || ((bool)TerminalInfoInteger(TERMINAL_CONNECTED) && login > 0 &&
                        AccountInfoDouble(ACCOUNT_BALANCE) > 0 && SymbolInfoDouble(_Symbol, SYMBOL_BID) > 0);
   if(!ok) { g_readySince = 0; return false; }
   if(!tester)
     {
      if(g_readySince == 0) g_readySince = TimeLocal();
      if(TimeLocal() - g_readySince < 5) return false;
     }
   g_ready = true;
   g_login = login;
   trade.SetTypeFillingBySymbol(_Symbol);
   if(GlobalVariableCheck(GvName("guardday"))) g_guardDay = (int)GlobalVariableGet(GvName("guardday"));
   if(InpAutoServerOffset && !tester) DetectOffset();
   UpdateAnchor();
   PrintFormat("[IBS] account %I64d loaded: balance %.2f, equity %.2f, FTMO day start %.2f, server UTC%+d (winter), New York now %s, $/pt/lot=%.4f",
               login, AccountInfoDouble(ACCOUNT_BALANCE), AccountInfoDouble(ACCOUNT_EQUITY), g_anchor, g_winterOffset,
               TimeToString(ServerToNy(TimeTradeServer()), TIME_DATE | TIME_MINUTES), MoneyPerPointPerLot(_Symbol));
   return true;
  }

//+------------------------------------------------------------------+
void Heartbeat()
  {
   if(!AccountReady()) return;
   if(InpAutoServerOffset && !g_offsetOk && !(bool)MQLInfoInteger(MQL_TESTER)) DetectOffset();
   datetime srv = TimeTradeServer();
   datetime nyNow = ServerToNy(srv);
   int key = DayKey(nyNow);
   int nowMin = MinOfDay(nyNow);
   int hhmm = (nowMin / 60) * 100 + nowMin % 60;
   if(key != g_reqDay) { g_reqDay = key; g_reqCount = 0; g_reqWarned = false; }
   UpdateAnchor();

   ulong own = 0;
   int nOwn = OwnPositions(own);
   if(nOwn == 0) { g_waitTick = false; g_closeFails = 0; g_closePending = false; }
   if(nOwn > 1) CloseDuplicates();
   double eq = AccountInfoDouble(ACCOUNT_EQUITY);

   // profit target (same rule as IntradayMomentum). "Done" only once the whole account is flat: until then
   // the other EA's close can still move the closed balance back below the target.
   if(InpTargetPct > 0 && !g_targetDone)
     {
      double tgt = InpInitialBalance * (1.0 + InpTargetPct / 100.0);
      double bal = AccountInfoDouble(ACCOUNT_BALANCE);
      if(!g_targetClosing && nOwn > 0 && (eq >= tgt + InpTargetBufferPct / 100.0 * InpInitialBalance || bal >= tgt))
        {
         g_targetClosing = true;
         PrintFormat("[IBS] PROFIT TARGET %.1f%% hit: equity %.2f, balance %.2f, closing", InpTargetPct, eq, bal);
        }
      if(g_targetClosing && HasPosition()) CloseAllSafe("profit target");
      bal = AccountInfoDouble(ACCOUNT_BALANCE);
      if(!HasPosition() && (g_targetClosing || bal >= tgt))
        {
         if(PositionsTotal() > 0)
           {
            if(!g_targetClosing)
               PrintFormat("[IBS] balance %.2f at the target %.2f: no entries until the other positions are closed", bal, tgt);
            g_targetClosing = true;
           }
         else
           {
            g_targetClosing = false;
            if(bal >= tgt) { g_targetDone = true; PrintFormat("[IBS] PROFIT TARGET DONE: closed balance %.2f >= %.2f. No more entries.", bal, tgt); }
            else PrintFormat("[IBS] target close slipped: balance %.2f < %.2f, trading continues", bal, tgt);
           }
        }
     }

   // equity guard (same thresholds as IntradayMomentum: both EAs close, so it covers the account)
   double floorBal = InpInitialBalance * (1.0 - InpMaxLossPct / 100.0);
   if(eq <= g_anchor - InpDailyGuardPct / 100.0 * InpInitialBalance || eq <= floorBal + 0.005 * InpInitialBalance)
     {
      if(g_guardDay != key)
        {
         PrintFormat("[IBS] EQUITY GUARD: equity %.2f, FTMO day start %.2f. Flat and no new entries today.", eq, g_anchor);
         g_guardDay = key;
         GvSave("guardday", key);
        }
      if(HasPosition()) CloseAllSafe("equity guard");
     }

   // exit at InpExitHHMM on the next session day; at once on a day that should not be held (weekend, holiday,
   // early close: only after a missed exit) or when the exit day was missed
   if(nOwn == 1 && PositionSelectByTicket(own))
     {
      int openKey = DayKey(ServerToNy((datetime)PositionGetInteger(POSITION_TIME)));
      int dtype = DayType(key);
      bool due = false;
      if(openKey != key)
        {
         if(dtype == 1 && hhmm >= InpExitHHMM) due = true;
         if(dtype != 1) due = true;
         if(openKey < key && PrevSessionKey(key) != openKey) due = true;
        }
      if(due)
        {
         g_closePending = true;
         if(CloseAllSafe("exit"))
            LogRow("SELL", nyNow, SymbolInfoDouble(_Symbol, SYMBOL_BID), 0, 0, 0, 0);
         return;                                       // nothing else until the position is gone
        }
     }

   // stop vs room: every minute, at once after a new FTMO day, and at once when the balance, the number of
   // positions or another position's stop changes (the other EA opened, closed, slipped past its stop, moved it)
   if(nOwn == 1 && !(g_waitTick && !g_inTick))
     {
      double rb = AccountInfoDouble(ACCOUNT_BALANCE), rs = OtherStopSig();
      int rn = PositionsTotal();
      if(srv - g_lastRiskCheck >= 60 || rb != g_lastRoomBal || rn != g_lastRoomNPos || rs != g_lastRoomSig)
        {
         g_lastRiskCheck = srv; g_lastRoomBal = rb; g_lastRoomNPos = rn; g_lastRoomSig = rs;
         CheckOwnStop(nowMin);
        }
     }

   // entry window: buy (yesterday's position: sold first if today is a signal day again)
   if(g_entryDoneDay == key) return;
   if(hhmm < InpEntryHHMM) return;
   if(hhmm > InpEntryLastHHMM) { g_entryDoneDay = key; return; }
   if(DayType(key) != 1 || DayType(NextDayKey(key)) != 1) { g_entryDoneDay = key; return; }   // never hold over a weekend/holiday
   if(g_targetDone || g_targetClosing || g_guardDay == key) { g_entryDoneDay = key; return; }
   if(g_closePending || nOwn > 1) return;                                   // a close is still under way
   if((int)GvGet("doneday", 0) == key) { g_entryDoneDay = key; return; }    // decided before a restart
   int rc;
   if(nOwn == 1)
     {
      if(!PositionSelectByTicket(own)) return;
      int openKey = DayKey(ServerToNy((datetime)PositionGetInteger(POSITION_TIME)));
      if(openKey >= key) { g_entryDoneDay = key; return; }                // bought today already
      if(srv - g_lastOpenTry < 10) return;
      g_lastOpenTry = srv;
      rc = TryRoll(key, nyNow);
      if(rc == 2) { g_lastOpenTry = 0; return; }                         // sold: buy again at the next heartbeat
     }
   else
     {
      if(EnteredOn(key)) { g_entryDoneDay = key; return; }
      if(srv - g_lastOpenTry < 10) return;
      g_lastOpenTry = srv;
      rc = TryEntry(key, nyNow);
     }
   if(rc != 0) { g_entryDoneDay = key; GvSave("doneday", key); }
  }

//+------------------------------------------------------------------+
int OnInit()
  {
   if(InpCheckSymbol && StringFind(_Symbol, "US100") < 0)
     {
      PrintFormat("[IBS] wrong chart: %s. Attach this EA to the US100.cash chart.", _Symbol);
      return INIT_FAILED;
     }
   if(InpMagic == 26111401)
     {
      Print("[IBS] InpMagic must differ from IntradayMomentum's magic 26111401");
      return INIT_FAILED;
     }
   ResetState();
   trade.SetExpertMagicNumber(InpMagic);
   trade.SetTypeFillingBySymbol(_Symbol);
   trade.SetDeviationInPoints(50);
   g_winterOffset = InpServerWinterOffset;
   string parts[];
   int n = StringSplit(InpExtraClosedDays, ',', parts);
   ArrayResize(g_extraDays, 0);
   for(int i = 0; i < n; i++)
     {
      string t = parts[i];
      StringTrimLeft(t); StringTrimRight(t);
      if(StringLen(t) == 0) continue;
      int v = (int)StringToInteger(t);
      if(StringLen(t) != 8 || v < 20000101 || v > 21001231 || DayKey(KeyToTime(v)) != v)
        {
         PrintFormat("[IBS] WARNING: InpExtraClosedDays entry '%s' ignored: use yyyymmdd, e.g. 20250109", t);
         continue;
        }
      int k = ArraySize(g_extraDays);
      ArrayResize(g_extraDays, k + 1);
      g_extraDays[k] = v;
     }
   PrintFormat("[IBS] v1.00 start: symbol=%s magic=%I64d notional=%.0f ibsMax=%.2f, waiting for the account to load", _Symbol, InpMagic, InpNotional, InpIbsMax);
   if(!(bool)MQLInfoInteger(MQL_TESTER) && !TerminalInfoInteger(TERMINAL_TRADE_ALLOWED)) Print("[IBS] WARNING: Algo Trading is OFF in the terminal");
   EventSetTimer(1);
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason) { EventKillTimer(); }
void OnTimer() { Heartbeat(); }
void OnTick()  { g_inTick = true; Heartbeat(); g_inTick = false; }
//+------------------------------------------------------------------+
