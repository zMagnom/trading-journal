//+------------------------------------------------------------------+
//| JournalSync - sends account history to your local trading journal |
//| READ ONLY: contains no order or position modification calls.      |
//+------------------------------------------------------------------+
#property copyright "Personal trading journal"
#property version   "1.00"
#property description "Read-only history sync. Never opens, changes or closes trades."

input string InpUrl       = "http://127.0.0.1/api/sync";  // Journal address
input string InpToken     = "";                           // Sync token (shown by the server)
input int    InpSeconds   = 15;                           // Sync every N seconds
input int    InpBatch     = 500;                          // Deals per request

int      g_sent       = 0;      // history index already delivered
datetime g_last_full  = 0;

int OnInit()
  {
   if(StringLen(InpToken)==0)
     {
      Alert("JournalSync: paste the sync token into the EA inputs.");
      return(INIT_PARAMETERS_INCORRECT);
     }
   EventSetTimer(MathMax(5,InpSeconds));
   return(INIT_SUCCEEDED);
  }

void OnDeinit(const int reason) { EventKillTimer(); Comment(""); }

void OnTimer() { Sync(); }

string Esc(string s)
  {
   StringReplace(s,"\\","\\\\");
   StringReplace(s,"\"","\\\"");
   for(int i=StringLen(s)-1;i>=0;i--)
      if(StringGetCharacter(s,i)<32) StringSetCharacter(s,i,' ');
   return(s);
  }

string Num(const double v) { return(DoubleToString(v,8)); }

// Money at risk if the entry's stop loss is hit (calculation only).
double RiskMoney(const ulong deal,const double sl)
  {
   long type=HistoryDealGetInteger(deal,DEAL_TYPE);
   if(sl<=0 || HistoryDealGetInteger(deal,DEAL_ENTRY)!=DEAL_ENTRY_IN) return(0);
   double result=0;
   ENUM_ORDER_TYPE side=(type==DEAL_TYPE_BUY)?ORDER_TYPE_BUY:ORDER_TYPE_SELL;
   if(!OrderCalcProfit(side,HistoryDealGetString(deal,DEAL_SYMBOL),
                       HistoryDealGetDouble(deal,DEAL_VOLUME),
                       HistoryDealGetDouble(deal,DEAL_PRICE),sl,result)) return(0);
   return(result<0 ? -result : 0);
  }

string DealJson(const ulong t)
  {
   double sl=HistoryDealGetDouble(t,DEAL_SL);
   double tp=HistoryDealGetDouble(t,DEAL_TP);
   return("{\"ticket\":"+(string)t+
          ",\"position_id\":"+(string)HistoryDealGetInteger(t,DEAL_POSITION_ID)+
          ",\"time\":"+(string)HistoryDealGetInteger(t,DEAL_TIME)+
          ",\"type\":"+(string)HistoryDealGetInteger(t,DEAL_TYPE)+
          ",\"entry\":"+(string)HistoryDealGetInteger(t,DEAL_ENTRY)+
          ",\"symbol\":\""+Esc(HistoryDealGetString(t,DEAL_SYMBOL))+"\""+
          ",\"volume\":"+Num(HistoryDealGetDouble(t,DEAL_VOLUME))+
          ",\"price\":"+Num(HistoryDealGetDouble(t,DEAL_PRICE))+
          ",\"profit\":"+Num(HistoryDealGetDouble(t,DEAL_PROFIT))+
          ",\"commission\":"+Num(HistoryDealGetDouble(t,DEAL_COMMISSION))+
          ",\"swap\":"+Num(HistoryDealGetDouble(t,DEAL_SWAP))+
          ",\"fee\":"+Num(HistoryDealGetDouble(t,DEAL_FEE))+
          ",\"sl\":"+Num(sl)+",\"tp\":"+Num(tp)+
          ",\"risk\":"+Num(RiskMoney(t,sl))+
          ",\"comment\":\""+Esc(HistoryDealGetString(t,DEAL_COMMENT))+"\"}");
  }

void Sync()
  {
   if(!TerminalInfoInteger(TERMINAL_CONNECTED) || AccountInfoInteger(ACCOUNT_LOGIN)==0) return;
   datetime now=TimeTradeServer();
   // Once an hour send everything again, so late corrections and missed deals heal.
   if(TimeLocal()-g_last_full>3600) { g_sent=0; g_last_full=TimeLocal(); }
   if(!HistorySelect(0,now+86400)) return;
   int total=HistoryDealsTotal();
   int from=(int)MathMax(0,g_sent-20);   // small overlap
   int to=(int)MathMin(total,from+MathMax(50,InpBatch));

   string deals="";
   for(int i=from;i<to;i++)
     {
      ulong ticket=HistoryDealGetTicket(i);
      if(ticket==0) continue;
      if(StringLen(deals)>0) deals+=",";
      deals+=DealJson(ticket);
     }

   string body="{\"account\":{\"login\":"+(string)AccountInfoInteger(ACCOUNT_LOGIN)+
               ",\"server\":\""+Esc(AccountInfoString(ACCOUNT_SERVER))+"\""+
               ",\"broker\":\""+Esc(AccountInfoString(ACCOUNT_COMPANY))+"\""+
               ",\"name\":\""+Esc(AccountInfoString(ACCOUNT_NAME))+"\""+
               ",\"currency\":\""+Esc(AccountInfoString(ACCOUNT_CURRENCY))+"\""+
               ",\"balance\":"+Num(AccountInfoDouble(ACCOUNT_BALANCE))+
               ",\"equity\":"+Num(AccountInfoDouble(ACCOUNT_EQUITY))+
               ",\"server_time\":"+(string)(long)now+"},\"deals\":["+deals+"]}";

   char data[],reply[];
   string reply_headers;
   int len=StringToCharArray(body,data,0,WHOLE_ARRAY,CP_UTF8);
   ArrayResize(data,len-1);   // drop the terminating zero
   string headers="Content-Type: application/json\r\nX-Sync-Token: "+InpToken+"\r\n";
   ResetLastError();
   int code=WebRequest("POST",InpUrl,headers,10000,data,reply,reply_headers);
   if(code==200)
     {
      g_sent=to;
      Comment("JournalSync (read only): ",g_sent,"/",total," deals, last sync ",
              TimeToString(TimeLocal(),TIME_SECONDS));
     }
   else
     {
      int err=GetLastError();
      string why=(code==-1) ? "error "+(string)err+" (is the address allowed in Tools > Options, and the server running?)"
                            : "HTTP "+(string)code+" "+CharArrayToString(reply);
      Comment("JournalSync: not synced - ",why);
      Print("JournalSync: ",why);
     }
  }
//+------------------------------------------------------------------+
