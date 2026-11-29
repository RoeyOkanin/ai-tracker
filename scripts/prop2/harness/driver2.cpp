// Runs IntradayMomentum v2.05 (A, magic 26111401) and IBSReversion v1.00 (B, magic 26112901) TOGETHER on one
// simulated FTMO account: same server, prices, positions, deal history, balance, equity and terminal global variables,
// each EA with its own inputs, timer and CTrade. Same options as driver.cpp (faults, restarts, VPS downtime, view lag,
// disconnects, re-logins ...), plus:
//   ea=both|imom|ibs        which EAs run (default both). ea=imom must give exactly driver.cpp ver=v205.
//   in.Name=value           IntradayMomentum inputs        ib.Name=value   IBSReversion inputs
//   order=alt|ab|ba         who gets each event first (alt: alternates every event)
//   snaponce=1              view=1: both EAs see the state taken before the FIRST of them ran (B does not see A's
//                           result of the same event) instead of each its own fresh view
//   trades_ibs=file         IBSReversion's trades (trades= gets IntradayMomentum's; format of driver.cpp + a swap column)
//   swap_long=PCT swap_short=PCT swap3=WEEKDAY   overnight swap, % per year (MT5 "by interest", 360 days), 3 days on WEEKDAY
// Extra checks: combined risk (what all positions can still lose down to their stops vs the room left to the FTMO day
// start - 4.75% and the floor + 0.25%), and IBS invariants (entry day/time, size, stop, holding past the exit).
#include "mql_shim.h"
#include <climits>
#include <type_traits>
Sim* S = nullptr;
string _Symbol = "US100.cash";
bool g_timerA = false, g_timerB = false, g_timerNone = false;
bool* g_timerSlot = &g_timerNone;
#ifdef A_V204                      // experiment: IntradayMomentum v2.04 (ignores the other EA's risk) next to IBS
#include "ea_v204.h"
typedef EA_v204 EA_A;
#else
#include "ea_v205.h"
typedef EA_v205 EA_A;
#endif
#include "ea_ibs.h"
typedef EA_ibs EA_B;

static datetime parseNy(const string& s)
  {
   int y = 0, mo = 0, d = 0, h = 0, mi = 0, se = 0;
   sscanf(s.c_str(), "%d-%d-%dT%d:%d:%d", &y, &mo, &d, &h, &mi, &se);
   MqlDateTime t{}; t.year = y; t.mon = mo; t.day = d; t.hour = h; t.min = mi; t.sec = se;
   return StructToTime(t) + 7 * 3600;
  }
static std::vector<string> splitc(const string& s) { std::vector<string> o; size_t a = 0; while(true) { size_t b = s.find(',', a); if(b == string::npos) { o.push_back(s.substr(a)); break; } o.push_back(s.substr(a, b - a)); a = b + 1; } return o; }
struct Win { datetime a, b; };
struct Reinit { datetime t; std::vector<std::pair<string, string>> in; bool ibs = false; };

struct Cfg
  {
   std::map<string, string> kv;
   std::vector<std::pair<string, string>> inputs, inputsB;
   std::vector<datetime> restarts;
   std::vector<Win> algooff, disc, t1s, dead, relogin, eqzero;
   std::vector<datetime> probes;
   std::vector<Reinit> reinits;
   std::vector<int> restartDaily;
   std::vector<int> holeDaily;
   std::vector<int> discDaily, algoDaily, reloginDaily, eqzeroDaily;
   int sync = 0;
   string get(const string& k, const string& d) const { auto it = kv.find(k); return it == kv.end() ? d : it->second; }
   string getB(const string& k, const string& d) const { for(auto it = inputsB.rbegin(); it != inputsB.rend(); ++it) if(it->first == k) return it->second; return d; }
  };

static int run(Cfg& c)
  {
   string which = c.get("ea", "both");
   const std::vector<std::pair<string, string>> inputsB0 = c.inputsB;   // IBS inputs before any reinit_ib
   bool useA = which == "both" || which == "imom", useB = which == "both" || which == "ibs";
   S = new Sim();
   S->spread = atof(c.get("spread", "0").c_str());
   S->balance = atof(c.get("balance", "100000").c_str());
   S->tester = atoi(c.get("tester", "0").c_str());
   S->volMax = atof(c.get("volmax", "100").c_str());
   S->leverage = atof(c.get("leverage", "30").c_str());
   S->viewMode = atoi(c.get("view", "0").c_str());
   S->tradeLag = atoi(c.get("tradelag", "0").c_str());
   S->balLag = atoi(c.get("ballag", "0").c_str());
   if(S->tradeLag > 0 || S->balLag > 0) S->viewMode = 1;
   S->slip = atof(c.get("slip", "0").c_str());
   S->spreadBp = atof(c.get("spread_bp", "0").c_str());
   S->slipBp = atof(c.get("slip_bp", "0").c_str());
   S->swapLong = atof(c.get("swap_long", "0").c_str());
   S->swapShort = atof(c.get("swap_short", "0").c_str());
   S->swap3 = atoi(c.get("swap3", "3").c_str());
   S->quiet = c.get("quiet", "0") == "1";
   string order = c.get("order", "alt");
   bool snapOnce = c.get("snaponce", "0") == "1";
   string logp = c.get("log", "");
   if(!logp.empty()) S->logf = fopen(logp.c_str(), "w");
   FILE* f = fopen(c.get("bars", "").c_str(), "r");
   if(!f) { fprintf(stderr, "no bars\n"); return 2; }
   SimBar b;
   while(fscanf(f, "%lld,%lf,%lf,%lf,%lf,%lld", &b.t, &b.o, &b.h, &b.l, &b.c, &b.v) == 6) S->bars.push_back(b);
   fclose(f);
   for(auto& kv : c.kv)
      if(kv.first.rfind("fault", 0) == 0)
        {
         auto p = splitc(kv.second);
         SimFault x; x.closes = p[0] == "closes" || p[0] == "both"; x.opens = p[0] == "opens" || p[0] == "both"; x.partial = p[0] == "partial";
         x.ghost = p[0] == "ghost"; x.late = (p[0] == "late" && p.size() > 4) ? atoi(p[4].c_str()) : 0;
         x.a = parseNy(p[1]); x.b = parseNy(p[2]); x.rc = atoi(p[3].c_str()); S->faults.push_back(x);
        }
   datetime t0 = parseNy(c.get("from", "2016-03-01")), t1 = parseNy(c.get("to", "2026-11-20")) + 86400;
   int tstep = atoi(c.get("tstep", "60").c_str());
   if(!c.restartDaily.empty() || !c.holeDaily.empty() || !c.discDaily.empty() || !c.algoDaily.empty() || !c.reloginDaily.empty() || !c.eqzeroDaily.empty())
     {
      std::vector<datetime> days;
      for(auto& x : S->bars) { datetime m = (x.t - 7 * 3600) % 86400; if(m == 570 * 60) days.push_back(x.t - 570 * 60); }
      for(size_t i = 0; i < days.size(); i++)
        {
         if(days[i] < t0 - 86400 || days[i] >= t1) continue;
         for(int m : c.restartDaily) c.restarts.push_back(days[i] + m * 60);
         if(c.discDaily.size() == 2) c.disc.push_back({days[i] + c.discDaily[0], days[i] + c.discDaily[1]});
         if(c.algoDaily.size() == 2) c.algooff.push_back({days[i] + c.algoDaily[0], days[i] + c.algoDaily[1]});
         if(c.reloginDaily.size() == 2) c.relogin.push_back({days[i] + c.reloginDaily[0], days[i] + c.reloginDaily[1]});
         if(c.eqzeroDaily.size() == 2) c.eqzero.push_back({days[i] + c.eqzeroDaily[0], days[i] + c.eqzeroDaily[1]});
         if(!c.holeDaily.empty() && i > 0)
            S->hides.push_back(SimHide{days[i] + c.holeDaily[0] * 60, days[i] + c.holeDaily[1] * 60, days[i - 1] + c.holeDaily[2] * 60, days[i] + c.holeDaily[0] * 60});
        }
      std::sort(S->hides.begin(), S->hides.end(), [](const SimHide& a, const SimHide& b) { return a.a < b.a; });
     }
   for(auto& w : c.relogin) c.t1s.push_back({w.a - 5, w.b + 30});
   for(auto& w : c.eqzero) c.t1s.push_back({w.a - 5, w.b + 30});
   long nb = (long)S->bars.size();
   long bi = std::lower_bound(S->bars.begin(), S->bars.end(), t0, [](const SimBar& x, datetime t) { return x.t < t; }) - S->bars.begin();
   if(bi < 1) { fprintf(stderr, "need history before from\n"); return 2; }
   S->cur = bi - 1; S->part = S->bars[bi - 1]; S->mid = S->bars[bi - 1].c; S->now = t0; S->open = false; S->lastTick = S->bars[bi - 1].t;
   auto inWin = [](const std::vector<Win>& w, datetime t) { for(auto& x : w) if(t >= x.a && t < x.b) return true; return false; };
   auto snapView = [&]() { if(S->viewMode && S->connected && !S->unsynced()) S->snap(); };
   EA_A* A = nullptr; EA_B* B = nullptr;
   auto mkA = [&]() { if(!useA) return; snapView(); A = new EA_A(); for(auto& kv : c.inputs) A->SetInput(kv.first, kv.second);
                      g_timerSlot = &g_timerA; g_timerA = false; int r = A->OnInit(); if(r != INIT_SUCCEEDED) printf("IMOM OnInit returned %d\n", r); };
   auto mkB = [&]() { if(!useB) return; snapView(); B = new EA_B(); for(auto& kv : c.inputsB) B->SetInput(kv.first, kv.second);
                      g_timerSlot = &g_timerB; g_timerB = false; int r = B->OnInit(); if(r != INIT_SUCCEEDED) printf("IBS OnInit returned %d\n", r); };
   long long evn = 0;
   auto both = [&](auto&& fa, auto&& fb) {
      bool ab = order == "ab" || (order == "alt" && (evn % 2 == 0));
      evn++;
      bool first = true;
      auto runA = [&]() { if(!A) return; g_timerSlot = &g_timerA; if(!snapOnce || first) snapView(); first = false; fa(); };
      auto runB = [&]() { if(!B) return; g_timerSlot = &g_timerB; if(!snapOnce || first) snapView(); first = false; fb(); };
      if(ab) { runA(); runB(); } else { runB(); runA(); }
      g_timerSlot = &g_timerNone; };
   mkA(); mkB();
   int dense = atoi(c.get("dense", "0").c_str());
   std::vector<std::pair<int, double>> tk;
   long tkBar = -1;
   auto buildTicks = [&](long b)
     {
      tk.clear();
      const SimBar& x = S->bars[b];
      bool contiguous = b > 0 && S->bars[b - 1].t + 300 == x.t;
      bool up = x.c >= x.o;
      std::pair<int, double> a[5] = {{0, contiguous ? S->bars[b - 1].c : x.o}, {1, x.o}, {75, up ? x.l : x.h}, {150, up ? x.h : x.l}, {290, x.c}};
      for(int i = 0; i < 5; i++)
        {
         tk.push_back(a[i]);
         if(dense > 0 && i < 4)
            for(int o = a[i].first + dense; o < a[i + 1].first; o += dense)
               tk.push_back({o, a[i].second + (a[i + 1].second - a[i].second) * (o - a[i].first) / double(a[i + 1].first - a[i].first)});
        }
      tkBar = b;
     };
   size_t k = 0;
   datetime t1sUntil = 0;
   auto nextTimer = [&](datetime t)
     {
      datetime n = ((t + 1) / tstep + 1) * tstep - 1;
      if(t + 1 < t1sUntil) return t + 1;
      if(inWin(c.t1s, t + 1)) return t + 1;
      for(auto& w : c.t1s) if(w.a > t && w.a < n) n = w.a;
      return n;
     };
   t1sUntil = t0 + 30;
   datetime nt = nextTimer(t0 - 1);
   size_t ri = 0, pi = 0, qi = 0;
   std::sort(c.reinits.begin(), c.reinits.end(), [](const Reinit& a, const Reinit& b) { return a.t < b.t; });
   std::sort(c.probes.begin(), c.probes.end());
   std::sort(c.restarts.begin(), c.restarts.end());
   double minEq = 1e18; datetime minEqT = 0;
   auto euDst = [](datetime utc) { MqlDateTime s; TimeToStruct(utc, s);
      auto lastSun = [](int y, int mo) { MqlDateTime a{}; a.year = y; a.mon = mo + 1; a.day = 1; datetime t = StructToTime(a) - 86400; MqlDateTime b; TimeToStruct(t, b); return b.day - b.day_of_week; };
      MqlDateTime a{}; a.year = s.year; a.mon = 3; a.day = lastSun(s.year, 3); a.hour = 1; MqlDateTime e{}; e.year = s.year; e.mon = 10; e.day = lastSun(s.year, 10); e.hour = 1;
      return utc >= StructToTime(a) && utc < StructToTime(e); };
   double eaInit = atof(c.get("in.InpInitialBalance", "100000").c_str());
   double initBal = S->balance, dayStart = S->balance, dayStartTrue = S->balance, dayMin = 1e18; int pday = -1; int breaches = 0; double worstDay = 0; int worstDayKey = 0;
   double ftmoDaily = atof(c.get("ftmo_daily", "5000").c_str()), ftmoMax = atof(c.get("ftmo_max", "10000").c_str());
   bool maxBreach = false;
   bool stopFtmo = c.get("stop_on_ftmo", "0") == "1";
   int passDays = atoi(c.get("pass_days", "4").c_str());
   string result = "TIMEOUT"; datetime resultT = 0;
   auto pragueKey = [&](datetime srv) { datetime saveNow = S->now; S->now = srv; datetime utc = S->gmt(); S->now = saveNow; MqlDateTime q; TimeToStruct(utc + (euDst(utc) ? 2 : 1) * 3600, q); return q.year * 10000 + q.mon * 100 + q.day; };
   auto tradingDays = [&]() { std::vector<int> ks; for(auto& d : S->deals) if(d.entry == 0) { int k = pragueKey(d.t); if(std::find(ks.begin(), ks.end(), k) == ks.end()) ks.push_back(k); } return (int)ks.size(); };
   auto ftmoCheck = [&]() {
      datetime utc = S->gmt(); MqlDateTime q; TimeToStruct(utc + (euDst(utc) ? 2 : 1) * 3600, q);
      int pk = q.year * 10000 + q.mon * 100 + q.day;
      if(pk != pday) { if(pday > 0 && dayStart - dayMin > worstDay) { worstDay = dayStart - dayMin; worstDayKey = pday; } pday = pk; dayStart = S->balance; dayStartTrue = S->balance; dayMin = S->equity(); }
      double eq = S->equity(); if(eq < dayMin) dayMin = eq;
      if(eq < dayStart - ftmoDaily) { if(breaches == 0 || pk != worstDayKey) { char bb[200]; snprintf(bb, sizeof(bb), "FTMO DAILY LOSS BREACH: equity %.2f < day start %.2f - %.0f", eq, dayStart, ftmoDaily); mql_log(bb); } breaches++; worstDayKey = pk; dayStart = -1e18; }
      if(!maxBreach && eq < eaInit - ftmoMax) { maxBreach = true; mql_log("FTMO MAX LOSS BREACH"); }
      if(stopFtmo && result == "TIMEOUT" && (breaches > 0 || maxBreach)) { result = maxBreach ? "FAIL_MAX" : "FAIL_DAILY"; resultT = S->now; } };
   long long ticks = 0, timers = 0;
   long long magicA = atoll(c.get("in.InpMagic", "26111401").c_str()), magicB = atoll(c.getB("InpMagic", "26112901").c_str());
   // ---- invariants checked on every event
   // IntradayMomentum (as driver.cpp): at most one position; nothing open outside 09:30-15:59 while the terminal is healthy
   size_t maxPosA = 0, maxPosB = 0; datetime stuckSince = 0, stuckMax = 0, stuckAt = 0, multiSince = 0, multiMax = 0;
   // IBSReversion: at most one position; never open on a non-session day while healthy; never held past 16:12 on a
   // session day after the day it was bought
   datetime multiSinceB = 0, multiMaxB = 0, stuckSinceB = 0, stuckMaxB = 0, stuckAtB = 0, lateSinceB = 0, lateMaxB = 0, lateAtB = 0;
   // combined risk: sum over positions of the loss down to their stops vs min(equity - (FTMO day start - 4.75%), equity - (floor + 0.25%))
   double riskTol = atof(c.get("risk_tol", "2").c_str());
   double riskMaxEx = 0; datetime riskMaxExAt = 0, riskSince = 0, riskLong = 0, riskLongAt = 0; long long riskSec = 0; datetime riskPrev = 0;
   // the same, counted only while the EAs can act (connected, Algo on, logged in, running, market open, no close/modify
   // fault): an excess the EAs could fix but did not. Outside those times the server stops alone hold the account, and
   // swap charged on a position held by force (VPS down at the exit, disconnect) can move the room by that swap.
   datetime riskSinceH = 0, riskLongH = 0, riskLongHAt = 0;
   long long noSlEvents = 0;
   bool riskLog = c.get("risk_log", "0") == "1"; double riskWinMax = 0;
   auto riskWinEnd = [&](datetime t) {
      if(riskLog && riskSince) printf("RISK_WINDOW %s .. %s dur=%llds max_excess=%.2f\n", TimeToString(riskSince - 7 * 3600, TIME_DATE | TIME_SECONDS).c_str(),
                                      TimeToString(t - 7 * 3600, TIME_DATE | TIME_SECONDS).c_str(), (long long)(t - riskSince), riskWinMax);
      riskWinMax = 0; };
   auto healthyAt = [&](datetime t, bool dead) {
      bool faultNow = false; for(auto& fl : S->faults) if(t >= fl.a && t < fl.b && (fl.closes || fl.partial)) faultNow = true;
      return S->connected && S->algo && !S->unsynced() && !dead && S->open && !faultNow; };
   auto dayTypeKey = [&](int key) { if(B) return B->DayType(key); if(A) return A->DayType(key); return 1; };
   auto invCheck = [&](datetime t, bool dead) {
      size_t na = 0, nbp = 0;
      for(auto& p : S->pos) { if(p.magic == magicA) na++; else if(p.magic == magicB) nbp++; }
      maxPosA = std::max(maxPosA, na); maxPosB = std::max(maxPosB, nbp);
      datetime ny = t - 7 * 3600; int key = Sim::nyKey(t); int m = (int)((ny % 86400) / 60);
      int dt_ = dayTypeKey(key);
      bool outside = dt_ == 0 || m < 570 || m >= (dt_ == 2 ? 765 : 959);
      bool healthy = healthyAt(t, dead);
      if(na > 0 && outside && healthy) { if(!stuckSince) stuckSince = t; if(t - stuckSince > stuckMax) { stuckMax = t - stuckSince; stuckAt = t; } }
      else stuckSince = 0;
      if(na > 1 && healthy) { if(!multiSince) multiSince = t; if(t - multiSince > multiMax) multiMax = t - multiSince; }
      else multiSince = 0;
      if(nbp > 1 && healthy) { if(!multiSinceB) multiSinceB = t; if(t - multiSinceB > multiMaxB) multiMaxB = t - multiSinceB; }
      else multiSinceB = 0;
      if(nbp > 0 && dt_ != 1 && healthy) { if(!stuckSinceB) stuckSinceB = t; if(t - stuckSinceB > stuckMaxB) { stuckMaxB = t - stuckSinceB; stuckAtB = t; } }
      else stuckSinceB = 0;
      bool late = false;
      if(nbp > 0 && dt_ == 1 && m >= 16 * 60 + 12 && healthy)
         for(auto& p : S->pos)
            if(p.magic == magicB)
              {
               if(Sim::nyKey(p.t) < key) late = true;
              }
      if(late) { if(!lateSinceB) lateSinceB = t; if(t - lateSinceB > lateMaxB) { lateMaxB = t - lateSinceB; lateAtB = t; } }
      else lateSinceB = 0;
      // combined risk
      if(S->pos.empty()) { riskWinEnd(t); riskSince = 0; riskSinceH = 0; riskPrev = t; return; }
      double R = 0;
      for(auto& p : S->pos)
        {
         double cur = p.type == 0 ? S->bid() : S->ask();
         if(p.sl <= 0) { R += cur * 0.045 * p.vol; if(p.vol > 0.011) noSlEvents++; continue; }
         R += std::max(0.0, p.type == 0 ? cur - p.sl : p.sl - cur) * p.vol;
        }
      double eq = S->equity();
      double room = std::min(eq - (dayStartTrue - 0.0475 * eaInit), eq - (eaInit * 0.9 + 0.0025 * eaInit));
      double ex = R - room;
      if(ex > riskTol)
        {
         if(ex > riskMaxEx) { riskMaxEx = ex; riskMaxExAt = t; }
         if(ex > riskWinMax) riskWinMax = ex;
         if(!riskSince) riskSince = t;
         if(t - riskSince > riskLong) { riskLong = t - riskSince; riskLongAt = t; }
         if(riskPrev && riskSince != t) riskSec += t - riskPrev;
         if(healthy) { if(!riskSinceH) riskSinceH = t; if(t - riskSinceH > riskLongH) { riskLongH = t - riskSinceH; riskLongHAt = t; } }
         else riskSinceH = 0;
        }
      else { riskWinEnd(t); riskSince = 0; riskSinceH = 0; }
      riskPrev = t; };
   while(true)
     {
      if(bi < nb && tkBar != bi) { buildTicks(bi); k = 0; }
      datetime tt = (bi < nb && S->bars[bi].t < t1) ? S->bars[bi].t + tk[k].first : LLONG_MAX;
      datetime tm = nt < t1 ? nt : LLONG_MAX;
      datetime tr = ri < c.restarts.size() ? c.restarts[ri] : LLONG_MAX;
      datetime tp = pi < c.probes.size() ? c.probes[pi] : LLONG_MAX;
      datetime tq = qi < c.reinits.size() ? c.reinits[qi].t : LLONG_MAX;
      datetime t = std::min(std::min(std::min(tt, tp), std::min(tm, tr)), tq);
      if(t == LLONG_MAX) break;
      if(stopFtmo && result != "TIMEOUT") break;
      if(stopFtmo && (!A || A->g_targetDone) && (!B || B->g_targetDone) && S->pos.empty() &&
         S->balance >= initBal * (1 + atof(c.get("in.InpTargetPct", "10").c_str()) / 100.0) - 1e-6 && tradingDays() >= passDays)
         { result = "PASS"; resultT = S->now; break; }
      S->now = t;
      S->rollover();
      if(!S->lateQ.empty()) { S->open = (S->cur >= 0 && t >= S->bars[S->cur].t && t < S->bars[S->cur].t + 300); S->runLate(); }
      S->algo = !inWin(c.algooff, t);
      S->connected = !inWin(c.disc, t);
      for(auto& w : c.relogin) if(t >= w.a && t < w.b && S->syncUntil < w.b) { S->syncUntil = w.b; S->resetLag(); }
      for(auto& w : c.eqzero) if(t >= w.a && t < w.b && S->eqZeroUntil < w.b) S->eqZeroUntil = w.b;
      if(t == tp && tp <= tt && tp <= tm && tp <= tr)
        {
         S->now = tp; char bb[600];
         if(A) { snprintf(bb, sizeof(bb), "PROBE IMOM: balance=%.2f equity=%.2f anchor=%.2f guardDay=%d targetDone=%d targetClosing=%d closePending=%d reqCount=%d",
                          S->balance, S->equity(), A->g_anchor, A->g_guardDay, (int)A->g_targetDone, (int)A->g_targetClosing, (int)A->g_closePending, A->g_reqCount); mql_log(bb); }
         if(B) { snprintf(bb, sizeof(bb), "PROBE IBS: anchor=%.2f guardDay=%d targetDone=%d targetClosing=%d closePending=%d entryDoneDay=%d reqCount=%d",
                          B->g_anchor, B->g_guardDay, (int)B->g_targetDone, (int)B->g_targetClosing, (int)B->g_closePending, B->g_entryDoneDay, B->g_reqCount); mql_log(bb); }
         for(auto& p : S->pos) { snprintf(bb, sizeof(bb), "   position %lu magic %lld %s %.2f lots @%.2f sl=%.2f float=%.2f", p.ticket, p.magic, p.type == 0 ? "LONG" : "SHORT", p.vol, p.price, p.sl, (p.type == 0 ? S->bid() - p.price : p.price - S->ask()) * p.vol); mql_log(bb); }
         pi++; continue;
        }
      if(t == tq && tq <= tt && tq <= tm && tq <= tr)
        {
         S->open = (t >= S->bars[S->cur].t && t < S->bars[S->cur].t + 300);
         Reinit& q = c.reinits[qi];
         if(q.ibs && B)
           {
            mql_log("=== IBS INPUTS CHANGED: OnDeinit(REASON_PARAMETERS) + OnInit, EA stays loaded ===");
            g_timerSlot = &g_timerB; B->OnDeinit(5);
            for(auto& kv : q.in) { B->SetInput(kv.first, kv.second); c.inputsB.push_back(kv); }
            g_timerB = false; snapView();
            int r = B->OnInit(); if(r != INIT_SUCCEEDED) printf("IBS OnInit returned %d\n", r);
           }
         else if(!q.ibs && A)
           {
            mql_log("=== INPUTS CHANGED: OnDeinit(REASON_PARAMETERS) + OnInit, EA stays loaded (MT5 keeps globals) ===");
            g_timerSlot = &g_timerA; A->OnDeinit(5);
            for(auto& kv : q.in) { A->SetInput(kv.first, kv.second); c.inputs.push_back(kv); }
            g_timerA = false; snapView();
            int r = A->OnInit(); if(r != INIT_SUCCEEDED) printf("OnInit returned %d\n", r);
           }
         g_timerSlot = &g_timerNone;
         qi++;
         t1sUntil = t + 30; nt = nextTimer(t);
         continue;
        }
      if(t == tr && tr <= tt && tr <= tm)
        {
         S->open = (t >= S->bars[S->cur].t && t < S->bars[S->cur].t + 300);
         mql_log(c.sync > 0 ? "=== EA RESTART (terminal/VPS restart, account loads after a few seconds) ===" : "=== EA RESTART (terminal/VPS restart) ===");
         if(A) { g_timerSlot = &g_timerA; A->OnDeinit(0); delete A; A = nullptr; }
         if(B) { g_timerSlot = &g_timerB; B->OnDeinit(0); delete B; B = nullptr; }
         if(c.sync > 0) S->syncUntil = t + c.sync;
         S->resetLag();
         t1sUntil = t + c.sync + 30;
         bool ab = order != "ba";
         if(ab) { mkA(); mkB(); } else { mkB(); mkA(); }
         g_timerSlot = &g_timerNone;
         ri++;
         nt = nextTimer(t);
         continue;
        }
      if(tt <= tm)
        {
         const SimBar& x = S->bars[bi];
         double p = tk[k].second;
         if(k == 0) { S->cur = bi; S->part = SimBar{x.t, p, p, p, p, 1}; }
         else { S->part.h = std::max(S->part.h, p); S->part.l = std::min(S->part.l, p); S->part.c = p; S->part.v = std::max(1LL, (long long)(x.v * (k + 1) / tk.size())); }
         if(tk[k].first == 1) S->part.o = x.o;
         S->mid = p; S->lastTick = t; S->open = true;
         S->checkStops();
         if(!inWin(c.dead, t) && !(S->viewMode && !S->connected))
           {
            both([&]() { A->OnTick(); }, [&]() { B->OnTick(); });
            ticks++;
           }
         double eq = S->equity(); if(eq < minEq) { minEq = eq; minEqT = t; }
         ftmoCheck(); invCheck(t, inWin(c.dead, t));
         if(++k == tk.size()) { k = 0; bi++; }
        }
      else
        {
         S->open = (S->cur >= 0 && t >= S->bars[S->cur].t && t < S->bars[S->cur].t + 300);
         if(!inWin(c.dead, t) && ((A && g_timerA) || (B && g_timerB)))
           {
            both([&]() { if(g_timerA) A->OnTimer(); }, [&]() { if(g_timerB) B->OnTimer(); });
            timers++;
           }
         ftmoCheck(); invCheck(t, inWin(c.dead, t));
         nt = nextTimer(t);
        }
     }
   // ---- invariants on entries
   int badDay = 0, badTime = 0, badNoEntry = 0, badGuard = 0, badTarget = 0, badVol = 0, badSl = 0; string badEx, badSlEx;
   std::map<int, double> dayOpen;
   for(auto& x : S->bars) if((x.t - 7 * 3600) % 86400 == 570 * 60) dayOpen[Sim::nyKey(x.t)] = x.o;
   double maxDpp = atof(c.get("in.InpDollarsPerPoint", "10").c_str());
   for(auto& q : c.reinits) if(!q.ibs) for(auto& kv : q.in) if(kv.first == "InpDollarsPerPoint") maxDpp = std::max(maxDpp, atof(kv.second.c_str()));
   double runBal = initBal, dayStartBal = initBal; int runPk = -1;
   for(auto& d : S->deals)
     {
      int pk = pragueKey(d.t);
      if(pk != runPk) { runPk = pk; dayStartBal = runBal; }
      if(d.entry == 0 && d.magic == magicA && d.comment != "IMOM min-days")
        {
         int key = Sim::nyKey(d.t);
         if(dayOpen.count(key) && d.vol > maxDpp * 25000.0 / dayOpen[key] * 1.5 + 0.011) badVol++;
         double risk = std::fabs(d.price - d.sl) * d.vol;
         // alone: as driver.cpp (closed balance); with IBS the combined risk check above covers the shared room
         if(d.sl <= 0 || risk > 0.045 * eaInit + 2 || (!B && (runBal - risk < eaInit * 0.9025 - 2 || runBal - risk < dayStartBal - 0.0475 * eaInit - 2)))
           { badSl++; if(badSlEx.empty()) { char bb[200]; snprintf(bb, sizeof(bb), " first_bad_sl: %s risk=%.0f balance=%.0f day_start=%.0f", TimeToString(d.t - 7 * 3600, TIME_DATE | TIME_SECONDS).c_str(), risk, runBal, dayStartBal); badSlEx = bb; } }
        }
      runBal += d.profit + d.swap;
     }
   for(auto& d : S->deals)
      if(d.entry == 0 && d.magic == magicA)
        {
         datetime ny = d.t - 7 * 3600; int key = Sim::nyKey(d.t); int sec = (int)(ny % 86400); bool micro = d.comment == "IMOM min-days";
         bool b1 = dayTypeKey(key) != 1, b2 = sec < 36000 || sec > 55800 + 360 || (sec - 36000) % 1800 > 360;
         bool b3 = !micro && c.get("in.InpNoEntryTimes", "").empty() && ((sec >= 43200 && sec <= 43200 + 360) || (sec >= 50400 && sec <= 50400 + 360));
         bool b4 = S->guardAt.count(key) && d.t > S->guardAt[key];
         bool b5 = !micro && S->targetDoneAt && d.t > S->targetDoneAt && c.reinits.empty();
         badDay += b1; badTime += b2; badNoEntry += b3; badGuard += b4; badTarget += b5;
         if((b1 || b2 || b3 || b4 || b5) && badEx.empty()) badEx = TimeToString(ny, TIME_DATE | TIME_SECONDS) + " " + d.comment;
        }
   if(A)
      printf("INVARIANTS max_positions=%zu stuck_outside_window_s=%lld%s bad_entry_day=%d bad_entry_time=%d bad_no_entry=%d entry_after_guard=%d entry_after_target=%d bad_volume=%d bad_sl=%d stale_close_requests=%lld two_positions_s=%lld%s%s\n",
             maxPosA, (long long)stuckMax, stuckMax ? (" (" + TimeToString(stuckAt - 7 * 3600, TIME_DATE | TIME_SECONDS) + ")").c_str() : "",
             badDay, badTime, badNoEntry, badGuard, badTarget, badVol, badSl, S->staleCloseReq, (long long)multiMax, badEx.empty() ? "" : (" first: " + badEx).c_str(), badSlEx.c_str());
   // IBS entries: session day followed by a session day, 16:05:00-16:20:59 NY (+60 s for late fills), not after its guard or
   // target, size <= notional / price, stop 1%..4% below the entry price
   int iDay = 0, iTime = 0, iGuard = 0, iTarget = 0, iVol = 0, iSl = 0, iN = 0; string iEx;
   // IBS input in effect at time t (command line, then reinit_ib changes up to t)
   auto ibAt = [&](const string& k, const string& def, datetime t) {
      string v = def; for(auto& kv : inputsB0) if(kv.first == k) v = kv.second;
      for(auto& q : c.reinits) if(q.ibs && q.t <= t) for(auto& kv : q.in) if(kv.first == k) v = kv.second;
      return atof(v.c_str()); };
   for(auto& d : S->deals)
      if(d.entry == 0 && d.magic == magicB)
        {
         iN++;
         double notional = ibAt("InpNotional", "70000", d.t), maxStop = ibAt("InpMaxStopPct", "4.0", d.t), minStop = ibAt("InpMinStopPct", "1.0", d.t);
         datetime ny = d.t - 7 * 3600; int key = Sim::nyKey(d.t); int sec = (int)(ny % 86400);
         MqlDateTime nx; TimeToStruct(ny + 86400, nx); int nkey = nx.year * 10000 + nx.mon * 100 + nx.day;
         bool b1 = dayTypeKey(key) != 1 || dayTypeKey(nkey) != 1;
         bool b2 = sec < 16 * 3600 + 5 * 60 || sec > 16 * 3600 + 21 * 60 + 60;
         bool b3 = S->guardAtIbs.count(key) && d.t > S->guardAtIbs[key];
         bool b4 = S->targetDoneAtIbs && d.t > S->targetDoneAtIbs;
         bool b5 = d.vol > notional / d.price + 0.011;
         double dist = d.price - d.sl;
         bool b6 = d.sl <= 0 || dist > d.price * maxStop / 100.0 + 0.02 || dist < d.price * minStop / 100.0 - 0.02;
         iDay += b1; iTime += b2; iGuard += b3; iTarget += b4; iVol += b5; iSl += b6;
         if((b1 || b2 || b3 || b4 || b5 || b6) && iEx.empty()) { char bb[200]; snprintf(bb, sizeof(bb), " first: %s vol=%.2f px=%.2f sl=%.2f", TimeToString(ny, TIME_DATE | TIME_SECONDS).c_str(), d.vol, d.price, d.sl); iEx = bb; }
        }
   if(B)
      printf("IBS_INVARIANTS entries=%d max_positions=%zu two_positions_s=%lld open_on_non_session_day_s=%lld%s held_past_exit_s=%lld%s bad_entry_day=%d bad_entry_time=%d entry_after_guard=%d entry_after_target=%d bad_volume=%d bad_sl=%d%s\n",
             iN, maxPosB, (long long)multiMaxB, (long long)stuckMaxB, stuckMaxB ? (" (" + TimeToString(stuckAtB - 7 * 3600, TIME_DATE | TIME_SECONDS) + ")").c_str() : "",
             (long long)lateMaxB, lateMaxB ? (" (" + TimeToString(lateAtB - 7 * 3600, TIME_DATE | TIME_SECONDS) + ")").c_str() : "",
             iDay, iTime, iGuard, iTarget, iVol, iSl, iEx.c_str());
   if(A && B)
      printf("RISK max_excess=%.2f%s longest_s=%lld%s total_s=%lld positions_without_stop_events=%lld modifies=%lld while_able_to_act_longest_s=%lld%s\n",
             riskMaxEx, riskMaxEx > 0 ? (" (" + TimeToString(riskMaxExAt - 7 * 3600, TIME_DATE | TIME_SECONDS) + ")").c_str() : "",
             (long long)riskLong, riskLong ? (" (" + TimeToString(riskLongAt - 7 * 3600, TIME_DATE | TIME_SECONDS) + ")").c_str() : "",
             riskSec, noSlEvents, S->modifies,
             (long long)riskLongH, riskLongH ? (" (" + TimeToString(riskLongHAt - 7 * 3600, TIME_DATE | TIME_SECONDS) + ")").c_str() : "");
   else if(B)
      printf("RISK max_excess=%.2f%s longest_s=%lld total_s=%lld modifies=%lld while_able_to_act_longest_s=%lld\n", riskMaxEx,
             riskMaxEx > 0 ? (" (" + TimeToString(riskMaxExAt - 7 * 3600, TIME_DATE | TIME_SECONDS) + ")").c_str() : "", (long long)riskLong, riskSec, S->modifies, (long long)riskLongH);
   if(A) { g_timerSlot = &g_timerA; A->OnDeinit(0); }
   if(B) { g_timerSlot = &g_timerB; B->OnDeinit(0); }
   auto writeTrades = [&](const string& path, long long mg)
     {
      if(path.empty()) return;
      FILE* o = fopen(path.c_str(), "w");
      fprintf(o, "pos,side,entry_srv,exit_srv,entry_px,exit_px,vol,profit,exit_why,entry_why,sl,swap\n");
      std::map<ulong, const SimDeal*> in;
      for(auto& d : S->deals) if(d.entry == 0 && d.magic == mg) in[d.pos] = &d;
      for(auto& d : S->deals)
         if(d.entry == 1 && in.count(d.pos))
           {
            const SimDeal* a = in[d.pos];
            fprintf(o, "%lu,%d,%lld,%lld,%.2f,%.2f,%.2f,%.2f,%s,%s,%.2f,%.2f\n", d.pos, a->type == 0 ? 1 : -1, a->t, d.t, a->price, d.price, a->vol, d.profit, d.comment.c_str(), a->comment.c_str(), a->sl, d.swap);
           }
      for(auto& p : S->pos)
         if(p.magic == mg)
            fprintf(o, "%lu,%d,%lld,%lld,%.2f,%.2f,%.2f,%.2f,%s,%s,%.2f,%.2f\n", p.ticket, p.type == 0 ? 1 : -1, p.t, (long long)0, p.price, S->mid, p.vol, (p.type == 0 ? S->bid() - p.price : p.price - S->ask()) * p.vol, "STILL_OPEN", p.comment.c_str(), p.sl, p.swap);
      fclose(o);
     };
   writeTrades(c.get("trades", ""), magicA);
   writeTrades(c.get("trades_ibs", ""), magicB);
   int maxAll = 0, maxSrv = 0, dAll = 0, dSrv = 0;
   for(auto& x : S->reqAllByDay) if(x.second > maxAll) { maxAll = x.second; dAll = x.first; }
   for(auto& x : S->reqSrvByDay) if(x.second > maxSrv) { maxSrv = x.second; dSrv = x.first; }
   printf("SUMMARY ver=%s balance=%.2f deals=%zu open_positions=%zu sl_hits=%lld ticks=%lld timers=%lld minEq=%.2f@%s\n",
          c.get("ver", "").c_str(), S->balance, S->deals.size(), S->pos.size(), S->slHits, ticks, timers, minEq, TimeToString(minEqT - 7 * 3600).c_str());
   if(S->swapLong != 0 || S->swapShort != 0) printf("SWAP total=%.2f (long %.3f%%/yr, short %.3f%%/yr, 3 days on weekday %d)\n", S->swapTotal, S->swapLong, S->swapShort, S->swap3);
   if(pday > 0 && dayStart - dayMin > worstDay) { worstDay = dayStart - dayMin; worstDayKey = pday; }
   printf("RESULT %s %s balance=%.2f days=%d\n", result.c_str(), resultT ? TimeToString(resultT - 7 * 3600).c_str() : "-", S->balance, tradingDays());
   printf("FTMO daily_breach_ticks=%d max_breach=%d worst_day_drawdown=%.2f (%d)\n", breaches, (int)maxBreach, worstDay, worstDayKey);
   printf("REQUESTS all=%lld server=%lld max/day all=%d (%d) server=%d (%d)\n", S->reqAll, S->reqSrv, maxAll, dAll, maxSrv, dSrv);
   printf("LOGTAGS");
   for(auto& x : S->tagCount) printf(" %s=%lld", x.first.c_str(), x.second);
   printf("\n");
   if(S->logf != stdout) fclose(S->logf);
   return 0;
  }

int main(int argc, char** argv)
  {
   Cfg c;
   for(int i = 1; i < argc; i++)
     {
      string a = argv[i];
      size_t e = a.find('=');
      if(e == string::npos) continue;
      string k = a.substr(0, e), v = a.substr(e + 1);
      if(k.rfind("in.", 0) == 0) { c.inputs.push_back({k.substr(3), v}); c.kv[k] = v; }
      else if(k.rfind("ib.", 0) == 0) c.inputsB.push_back({k.substr(3), v});
      else if(k == "restart") c.restarts.push_back(parseNy(v));
      else if(k == "algooff") { auto p = splitc(v); c.algooff.push_back({parseNy(p[0]), parseNy(p[1])}); }
      else if(k == "disconnect") { auto p = splitc(v); c.disc.push_back({parseNy(p[0]), parseNy(p[1])}); }
      else if(k == "eadead") { auto p = splitc(v); c.dead.push_back({parseNy(p[0]), parseNy(p[1])}); }
      else if(k == "probe") c.probes.push_back(parseNy(v));
      else if(k == "reinit" || k == "reinit_ib")   // reinit=YYYY-MM-DDTHH:MM:SS;Name=Value;...   (reinit_ib: IBSReversion's inputs)
        {
         Reinit q; q.ibs = (k == "reinit_ib"); size_t a2 = 0; bool first = true;
         while(true)
           {
            size_t b2 = v.find(';', a2); string part = v.substr(a2, b2 == string::npos ? string::npos : b2 - a2);
            if(first) { q.t = parseNy(part); first = false; }
            else { size_t e2 = part.find('='); if(e2 != string::npos) q.in.push_back({part.substr(0, e2), part.substr(e2 + 1)}); }
            if(b2 == string::npos) break;
            a2 = b2 + 1;
           }
         c.reinits.push_back(q);
        }
      else if(k == "restart_daily") { for(auto& x : splitc(v)) { int hm = atoi(x.c_str()); c.restartDaily.push_back(hm / 100 * 60 + hm % 100); } }
      else if(k == "restart_every") { int st = atoi(v.c_str()); for(int m = 560; m <= 970; m += st) c.restartDaily.push_back(m); }
      else if(k == "hole_daily") { for(auto& x : splitc(v)) { int hm = atoi(x.c_str()); c.holeDaily.push_back(hm / 100 * 60 + hm % 100); } }
      else if(k == "sync") c.sync = atoi(v.c_str());
      else if(k == "relogin") { auto p = splitc(v); c.relogin.push_back({parseNy(p[0]), parseNy(p[1])}); }
      else if(k == "eqzero") { auto p = splitc(v); c.eqzero.push_back({parseNy(p[0]), parseNy(p[1])}); }
      else if(k == "disconnect_daily" || k == "algooff_daily" || k == "relogin_daily" || k == "eqzero_daily")
        { auto p = splitc(v); auto& d = (k == "disconnect_daily") ? c.discDaily : (k == "algooff_daily") ? c.algoDaily : (k == "relogin_daily") ? c.reloginDaily : c.eqzeroDaily;
          for(auto& x : p) { int t = atoi(x.c_str()); d.push_back(t / 10000 * 3600 + t / 100 % 100 * 60 + t % 100); } }
      else if(k == "timer1s") { auto p = splitc(v); c.t1s.push_back({parseNy(p[0]), parseNy(p[1])}); }
      else if(k == "fault") c.kv["fault" + std::to_string(i)] = v;
      else c.kv[k] = v;
     }
   return run(c);
  }
