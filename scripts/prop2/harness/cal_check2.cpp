// Prints DayType / NextDayKey / PrevSessionKey of IntradayMomentum v2.05 and IBSReversion for 2016-2035 (real EA code).
#include "mql_shim.h"
Sim* S = nullptr;
string _Symbol = "US100.cash";
bool g_timerNone = false;
bool* g_timerSlot = &g_timerNone;
#include "ea_v205.h"
#include "ea_ibs.h"
int main()
  {
   S = new Sim();
   EA_v205* a = new EA_v205(); EA_ibs* b = new EA_ibs();
   MqlDateTime x{}; x.year = 2016; x.mon = 1; x.day = 1; datetime t = StructToTime(x);
   MqlDateTime y{}; y.year = 2036; y.mon = 1; y.day = 1; datetime end = StructToTime(y);
   for(; t < end; t += 86400)
     {
      MqlDateTime s; TimeToStruct(t, s);
      int key = s.year * 10000 + s.mon * 100 + s.day;
      printf("%d,%d,%d,%d,%d\n", key, a->DayType(key), b->DayType(key), b->NextDayKey(key), b->PrevSessionKey(key));
     }
   return 0;
  }
