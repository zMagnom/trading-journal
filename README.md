# Trading journal (MT5 auto-sync, read only)

Runs entirely on your Windows VPS. Needs Python 3.10 or newer and nothing else.

**Using the installed Windows app?** Skip steps 1 and 2: start Trading Journal, click
**Copy sync token**, and get the EA from **Open MT5 file folder**. To publish the app, see `PUBLISHING.md`.

## 1. Try it with made-up data
    python server.py --demo
Open http://127.0.0.1 in the VPS browser. Stop with Ctrl+C.

## 2. Run it for real
1. Install Python from python.org (tick "Add python.exe to PATH").
2. Unzip this folder, for example to `C:\journal`.
3. Double-click `start.bat`. Copy the **sync token** it prints.

## 3. Connect MT5
1. In MT5: **File > Open Data Folder > MQL5 > Experts**. Copy `mt5/JournalSync.mq5` there.
2. Open it in MetaEditor (F4) and press **F7** to compile. Expect 0 errors.
3. MT5: **Tools > Options > Expert Advisors > Allow WebRequest for listed URL**, add `http://127.0.0.1`.
4. Drag **JournalSync** onto any one chart. Paste the token into `InpToken`.
   Leave "Allow Algo Trading" unticked: the EA never trades.
5. The chart's top-left corner shows `JournalSync (read only): N/N deals`.
6. In MT5's **History** tab choose **All History**, so the terminal has your full record.

**Extra safety:** log the syncing terminal in with your **investor (read-only) password**.
Then nothing on that terminal can trade.

**Several accounts:** one terminal syncs one logged-in account. Install a separate MT5
copy per account and attach the EA in each, all with the same token.

**Funded accounts:** check your firm's rules on VPS use and extra logins before connecting.

## 4. Keep it running
- When leaving Remote Desktop, **disconnect** (close the window). Do not sign out.
- Start after a reboot: Task Scheduler > Create Task > trigger "At log on" > action `C:\journal\start.bat`.
  MT5 must also be started (put a shortcut in `shell:startup`).

## 5. Set up accounts
On the **Accounts** page set each account to private, funded or challenge, and enter your
firm's limits. Untick "Active" to drop a closed account from the combined view.

## Backups
Stop the server and copy the `data` folder. It holds your trades, notes, screenshots and token.

## Security
The server listens only on 127.0.0.1, so it is not reachable from the internet.
Do not expose it with port forwarding or a tunnel: the web pages have no login.
Anyone who can sign in to the VPS can read the journal.

## Port 80 is busy
MT5 can only send web requests to ports 80 and 443, so the journal needs port 80.
In an admin terminal run `netstat -ano | findstr :80` to see what holds it (often IIS:
"World Wide Web Publishing Service" in Services; stop it if you do not use it).

## Limits of this version
- Prop firm figures are estimates. Intraday equity is sampled every 15 seconds while MT5 runs,
  and firms differ on how they reset and trail limits.
- A stop added after entry may not count as "stop at entry" and gives no R value.
- Combined views need accounts in the same currency.
- AI review is copy and paste (Behavior page); the app sends nothing anywhere.

## Tests
    python -m unittest discover tests
