; Inno Setup. Per-user install: no administrator rights needed.
[Setup]
AppId={{6F1C2B7A-9D4E-4C1B-8E55-2A7F3D9B1C40}
AppName=Trading Journal
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\TradingJournal
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
OutputDir=..\release
OutputBaseFilename=TradingJournalSetup
CloseApplications=yes

[Tasks]
Name: "desktop"; Description: "Create a desktop shortcut"
Name: "startup"; Description: "Start when I sign in to Windows"; Flags: unchecked

[Files]
Source: "..\dist\TradingJournal\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{userprograms}\Trading Journal"; Filename: "{app}\TradingJournal.exe"
Name: "{userdesktop}\Trading Journal"; Filename: "{app}\TradingJournal.exe"; Tasks: desktop
Name: "{userstartup}\Trading Journal"; Filename: "{app}\TradingJournal.exe"; Tasks: startup

[Run]
Filename: "{app}\TradingJournal.exe"; Description: "Start Trading Journal"; Flags: nowait postinstall
