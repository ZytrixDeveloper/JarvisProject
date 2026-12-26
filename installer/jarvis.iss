; Jarvis installer (Inno Setup 6.7+), built by app/tools/build.py in two sizes:
;   Jarvis-Setup.exe           small, for GitHub and for updates; the AI models are downloaded at the first start
;   Jarvis-Setup-Complete.exe  (/DFull) with every AI model inside: works without downloading anything
#define AppName "J.A.R.V.I.S."
; build.py passes /DAppVersion from app/jarvis_core/config.py
#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#define AppExe "Jarvis.exe"
; ISCC /DTest builds a harmless copy for trying out the installer: own ID, no shortcuts, no uninstaller,
; no autostart, and it doesn't open Jarvis. /DTest=look also leaves out the app itself (builds in seconds).
#ifdef Test
  #define Suffix "-test"
  #if Test == "look"
    #define LookOnly
  #endif
#else
  #define Suffix ""
#endif
#define Art "..\app\assets\setup"
#define AI "..\vendor\ai"
#ifdef Full
  #define Name "Jarvis-Setup-Complete"
#else
  #define Name "Jarvis-Setup"
#endif

[Setup]
AppId={{8F3C1B2A-6D4E-4C1B-9F7A-2B5E1C0D9A11}{#Suffix}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=ZytrixDeveloper
AppPublisherURL=https://zytrixdeveloper.github.io/JarvisProject/
AppSupportURL=https://github.com/ZytrixDeveloper/JarvisProject
DefaultDirName={autopf}\Jarvis
DefaultGroupName=Jarvis
DisableProgramGroupPage=yes
; Installs for the current user without admin rights (admin can still pick "all users").
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename={#Name}{#Suffix}
#ifdef Test
Uninstallable=no
UsePreviousAppDir=no
#endif
SetupIconFile=..\app\assets\jarvis.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
#ifdef Test
Compression=zip/1
#else
Compression=lzma2/normal
#endif
SolidCompression=yes
; Artwork from app/assets/make_assets.py. The reactor animation and progress bar are in [Code].
WizardStyle=modern dark polar hidebevels includetitlebar
WizardBackColor=#03080e
WizardBackImageFile={#Art}\back.png
WizardImageFile={#Art}\side.png
WizardSmallImageFile={#Art}\small.png
DisableWelcomePage=no
ShowLanguageDialog=no
; Versions before 0.3.0 only had English and would keep updates in English for ever: follow Windows instead.
UsePreviousLanguage=no
CloseApplications=yes
; Always write %TEMP%\Setup Log *.txt so failed installs/updates can be diagnosed.
SetupLogging=yes
VersionInfoVersion={#AppVersion}
VersionInfoCompany=ZytrixDeveloper
VersionInfoDescription=J.A.R.V.I.S. Setup
VersionInfoProductName=J.A.R.V.I.S.
VersionInfoProductVersion={#AppVersion}
VersionInfoCopyright=Copyright (c) 2026 ZytrixDeveloper

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "slovak"; MessagesFile: "compiler:Languages\Slovak.isl"
Name: "czech"; MessagesFile: "compiler:Languages\Czech.isl"

[Messages]
english.WelcomeLabel1=At your service.
english.WelcomeLabel2=Setup will install Jarvis {#AppVersion}, your personal AI assistant.%n%nTalk to him, let him control your PC, look at your screen, design 3D models and much more.%n%nEverything is included: the AI runs on your own PC and you don't need any other program.
english.FinishedHeadingLabel=All systems are online.
english.FinishedLabelNoIcons=Jarvis is installed and starting up.%n%nSay "Hey Jarvis" or press Ctrl+Alt+J.
english.FinishedLabel=Jarvis is installed and starting up.%n%nSay "Hey Jarvis" or press Ctrl+Alt+J.
english.ClickFinish=
slovak.WelcomeLabel1=K vašim službám.
slovak.WelcomeLabel2=Sprievodca nainštaluje Jarvis {#AppVersion}, vášho osobného AI asistenta.%n%nRozprávajte sa s ním, nechajte ho ovládať počítač, pozrieť sa na obrazovku, navrhovať 3D modely a oveľa viac.%n%nVšetko je zahrnuté: AI beží priamo vo vašom počítači a nepotrebujete žiadny iný program.
slovak.FinishedHeadingLabel=Všetky systémy sú online.
slovak.FinishedLabelNoIcons=Jarvis je nainštalovaný a práve sa spúšťa.%n%nPovedzte „Hey Jarvis“ alebo stlačte Ctrl+Alt+J.
slovak.FinishedLabel=Jarvis je nainštalovaný a práve sa spúšťa.%n%nPovedzte „Hey Jarvis“ alebo stlačte Ctrl+Alt+J.
slovak.ClickFinish=
czech.WelcomeLabel1=K vašim službám.
czech.WelcomeLabel2=Průvodce nainstaluje Jarvis {#AppVersion}, vašeho osobního AI asistenta.%n%nMluvte s ním, nechte ho ovládat počítač, podívat se na obrazovku, navrhovat 3D modely a mnohem víc.%n%nVšechno je zahrnuto: AI běží přímo ve vašem počítači a nepotřebujete žádný jiný program.
czech.FinishedHeadingLabel=Všechny systémy jsou online.
czech.FinishedLabelNoIcons=Jarvis je nainstalovaný a právě se spouští.%n%nŘekněte „Hey Jarvis“ nebo stiskněte Ctrl+Alt+J.
czech.FinishedLabel=Jarvis je nainstalovaný a právě se spouští.%n%nŘekněte „Hey Jarvis“ nebo stiskněte Ctrl+Alt+J.
czech.ClickFinish=

[CustomMessages]
english.Shortcuts=Shortcuts:
english.Desktop=Create a &desktop shortcut
english.Startup=Startup:
english.Autostart=Start Jarvis in the background with &Windows (recommended)
english.Tip1=Say "Hey Jarvis" or clap twice to wake him up.
english.Tip2=Ask "What's on my screen?" and he takes a look.
english.Tip3="Design me a racing drone" opens the new 3D Lab.
english.Tip4=He answers in the language you speak.
english.Tip5=He always asks before doing anything risky.
english.Tip6="Remind me at 20:00 to stretch" works too.
english.Blocked=Your antivirus (for example Avast, 360 Total Security or Windows Security) blocked a part of Jarvis while it was being installed.%n%nOpen your antivirus, restore it if it is in quarantine, add this folder as an exception, then run this installer again:
slovak.Shortcuts=Odkazy:
slovak.Desktop=Vytvoriť odkaz na &ploche
slovak.Startup=Spúšťanie:
slovak.Autostart=Spúšťať Jarvis na pozadí spolu s &Windows (odporúčané)
slovak.Tip1=Povedzte „Hey Jarvis“ alebo dvakrát tlesknite a zobudí sa.
slovak.Tip2=Spýtajte sa „Čo mám na obrazovke?“ a on sa pozrie.
slovak.Tip3=„Navrhni mi pretekársky dron“ otvorí nový 3D Lab.
slovak.Tip4=Odpovedá v jazyku, ktorým hovoríte.
slovak.Tip5=Pred každou rizikovou akciou sa vás najprv opýta.
slovak.Tip6=Funguje aj „Pripomeň mi o 20:00 strečing“.
slovak.Blocked=Váš antivírus (napríklad Avast, 360 Total Security alebo Zabezpečenie Windows) zablokoval súčasť programu Jarvis počas inštalácie.%n%nOtvorte antivírus, obnovte ju z karantény, pridajte tento priečinok medzi výnimky a spustite inštalátor znova:
czech.Shortcuts=Zástupci:
czech.Desktop=Vytvořit zástupce na &ploše
czech.Startup=Spouštění:
czech.Autostart=Spouštět Jarvis na pozadí spolu s &Windows (doporučeno)
czech.Tip1=Řekněte „Hey Jarvis“ nebo dvakrát tleskněte a probudí se.
czech.Tip2=Zeptejte se „Co mám na obrazovce?“ a on se podívá.
czech.Tip3=„Navrhni mi závodní dron“ otevře nový 3D Lab.
czech.Tip4=Odpovídá v jazyce, kterým mluvíte.
czech.Tip5=Před každou rizikovou akcí se vás nejdřív zeptá.
czech.Tip6=Funguje i „Připomeň mi ve 20:00 protažení“.
czech.Blocked=Váš antivirus (například Avast, 360 Total Security nebo Zabezpečení Windows) zablokoval součást programu Jarvis během instalace.%n%nOtevřete antivirus, obnovte ju z karantény, přidejte tuto složku mezi výjimky a spusťte instalátor znovu:

[Tasks]
Name: "desktopicon"; Description: "{cm:Desktop}"; GroupDescription: "{cm:Shortcuts}"
Name: "startup"; Description: "{cm:Autostart}"; GroupDescription: "{cm:Startup}"

[Files]
; First, so Setup can unpack them before the big files.
Source: "{#Art}\reactor_*.png"; Flags: dontcopy noencryption
Source: "{#Art}\chime.wav"; Flags: dontcopy noencryption
#ifdef LookOnly
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion; AfterInstall: PretendToWork
#else
Source: "..\app\dist\Jarvis\*"; Excludes: "\Jarvis.exe"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
; The AI engine, and in the complete version the models. Model files can't be compressed, so don't try.
Source: "{#AI}\engine\*"; Excludes: "llama-server.exe"; DestDir: "{app}\ai\engine"; Flags: ignoreversion
#ifdef Full
Source: "{#AI}\wakeword\*"; DestDir: "{app}\ai\wakeword"; Flags: ignoreversion
Source: "{#AI}\whisper-small\*"; DestDir: "{app}\ai\whisper-small"; Flags: ignoreversion nocompression solidbreak
Source: "{#AI}\llm\*.gguf"; DestDir: "{app}\ai\llm"; Flags: ignoreversion nocompression
#endif
; Jarvis.exe is placed by [Code] (PlaceExe) with retries: antivirus scanners lock every
; brand-new EXE for a few seconds, and Setup's own 4-second retry then aborts the whole install.
Source: "..\app\dist\Jarvis\Jarvis.exe"; Flags: dontcopy solidbreak
Source: "{#AI}\engine\llama-server.exe"; Flags: dontcopy
; Last entry: once every other file is in place, Jarvis.exe goes in too (before [Run] opens it).
Source: "third-party.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion; AfterInstall: PlaceExeNow
#endif

#ifndef Test
[Icons]
Name: "{group}\Jarvis"; Filename: "{app}\{#AppExe}"
Name: "{group}\Uninstall Jarvis"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Jarvis"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

; "Start with Windows" is set in [Code] (EnableAutostart), not [Registry]: antivirus programs often
; block new apps from writing the Run key, and a failed [Registry] entry aborts the whole install.

[Run]
; Open Jarvis as soon as it's installed: after a normal install and after silent self-updates.
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: ExePlaced

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
; settings, memory, login, speech + wake-word models, logs
Type: filesandordirs; Name: "{userappdata}\Jarvis"
Type: files; Name: "{userstartup}\Jarvis.lnk"
#endif

[Code]
const
  Frames = 30;
  Tips = 6;
  Cyan = $FFD329;  // colours are $bbggrr
  Ice = $FFF3BE;
  Haze = $BFA27A;

var
  JarvisExePlaced: Boolean;
  Reactors: array [0..2] of TBitmapImage;  // welcome, installing, finished
  Frame, Ticks: Integer;
  Timer: LongWord;
  BarBack, BarFill: TPanel;
  PercentLabel, TipLabel: TNewStaticText;

function SetTimer(Wnd, Id, Elapse, Func: LongWord): LongWord; external 'SetTimer@user32.dll stdcall';
function KillTimer(Wnd, Id: LongWord): LongWord; external 'KillTimer@user32.dll stdcall';
function GetWindowLong(Wnd: HWND; Index: Integer): LongInt; external 'GetWindowLongW@user32.dll stdcall';
function SetWindowLong(Wnd: HWND; Index: Integer; Value: LongInt): LongInt; external 'SetWindowLongW@user32.dll stdcall';
function PlaySound(Name: String; Module, Flags: LongWord): Boolean; external 'PlaySoundW@winmm.dll stdcall delayload';

{ ---------------------------------------------------------------- the look }

procedure ShowTip(Index: Integer);
begin
  TipLabel.Caption := CustomMessage('Tip' + IntToStr(Index mod Tips + 1));
end;

procedure Animate(Wnd, Msg, Id, Time: LongWord);
var
  I: Integer;
begin
  try
    case WizardForm.CurPageID of
      wpWelcome: I := 0;
      wpInstalling: I := 1;
      wpFinished: I := 2;
    else
      Exit;
    end;
    Frame := (Frame + 1) mod Frames;
    Reactors[I].PngImage.LoadFromFile(Format(ExpandConstant('{tmp}\reactor_%.2d.png'), [Frame]));
    Ticks := Ticks + 1;
    if (I = 1) and (Ticks mod 55 = 0) then
      ShowTip(Ticks div 55);
  except
    KillTimer(0, Timer);  // the animation is only decoration: never let it disturb the installation
    Timer := 0;
  end;
end;

function AddReactor(Page: TNewNotebookPage; X, Y, Size: Integer): TBitmapImage;
begin
  Result := TBitmapImage.Create(WizardForm);
  Result.Parent := Page;
  Result.SetBounds(X, Y, Size, Size);
  Result.Stretch := True;
  Result.BackColor := clNone;  // see-through, so the window background shows around the rings
  Result.PngImage.LoadFromFile(ExpandConstant('{tmp}\reactor_00.png'));
end;

function AddLabel(Y, H, Points: Integer; Colour: TColor): TNewStaticText;
begin
  Result := TNewStaticText.Create(WizardForm);
  Result.Parent := WizardForm.InstallingPage;
  Result.AutoSize := False;
  Result.WordWrap := True;
  Result.Alignment := taCenter;
  Result.StyleElements := [seClient, seBorder];  // not seFont: keep the colour below
  Result.Font.Name := 'Bahnschrift';
  Result.Font.Size := Points;
  Result.Font.Color := Colour;
  Result.SetBounds(0, Y, WizardForm.InstallingPage.Width, H);
end;

function AddPanel(Parent: TWinControl; Colour: TColor): TPanel;
begin
  Result := TPanel.Create(WizardForm);
  Result.Parent := Parent;
  Result.StyleElements := [];
  Result.BevelOuter := bvNone;
  Result.ParentBackground := False;
  Result.Color := Colour;
end;

procedure Headline(L: TNewStaticText);
begin
  L.StyleElements := [seClient, seBorder];
  L.Font.Name := 'Bahnschrift';
  L.Font.Size := 19;
  L.Font.Color := Ice;
end;

procedure InitializeWizard;
var
  Side, Size, W, Y: Integer;
begin
  try
    ExtractTemporaryFiles('{tmp}\reactor_*.png');
    Headline(WizardForm.WelcomeLabel1);
    Headline(WizardForm.FinishedHeadingLabel);
    WizardForm.PageNameLabel.StyleElements := [seClient, seBorder];
    WizardForm.PageNameLabel.Font.Name := 'Bahnschrift';
    WizardForm.PageNameLabel.Font.Color := Cyan;

    { above the title in side.png }
    Side := WizardForm.WizardBitmapImage.Width;
    Size := Side * 90 div 100;
    Y := WizardForm.WizardBitmapImage.Height * 34 div 100 - Size div 2;
    Reactors[0] := AddReactor(WizardForm.WelcomePage, (Side - Size) div 2, Y, Size);
    Reactors[2] := AddReactor(WizardForm.FinishedPage, (Side - Size) div 2, Y, Size);

    { the installing page: reactor, percentage, neon bar, tips }
    W := WizardForm.InstallingPage.Width;
    Size := WizardForm.InstallingPage.Height * 52 div 100;
    Reactors[1] := AddReactor(WizardForm.InstallingPage, (W - Size) div 2, 0, Size);
    Y := Size + ScaleY(4);
    PercentLabel := AddLabel(Y, ScaleY(32), 17, Ice);
    PercentLabel.Caption := '0 %';
    Y := Y + ScaleY(36);
    BarBack := AddPanel(WizardForm.InstallingPage, $3A2A14);
    BarBack.SetBounds(ScaleX(30), Y, W - ScaleX(60), ScaleY(6));
    BarFill := AddPanel(BarBack, Cyan);
    BarFill.SetBounds(0, 0, 0, BarBack.Height);
    Y := Y + ScaleY(16);
    TipLabel := AddLabel(Y, ScaleY(40), 10, Haze);
    ShowTip(0);
    WizardForm.ProgressGauge.Visible := False;
    WizardForm.FilenameLabel.Visible := False;
    WizardForm.StatusLabel.Visible := False;
    Timer := SetTimer(0, 0, 70, CreateCallback(@Animate));
  except
    Log('Artwork skipped: ' + GetExceptionMessage);
    WizardForm.ProgressGauge.Visible := True;
    WizardForm.StatusLabel.Visible := True;
  end;
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
begin
  if (BarFill = nil) or (MaxProgress <= 0) then
    Exit;
  BarFill.Width := Round(Int64(BarBack.Width) * CurProgress / MaxProgress);
  PercentLabel.Caption := IntToStr(Round(100.0 * CurProgress / MaxProgress)) + ' %';
end;

{ WS_EX_COMPOSITED: Windows draws a page off-screen first, so the animation can't flicker. Only on the pages
  that move, never on the whole window: there it kept Setup so busy with drawing that Install did nothing. }
procedure DoubleBuffer(Page: TNewNotebookPage);
begin
  SetWindowLong(Page.Handle, -20, GetWindowLong(Page.Handle, -20) or $02000000);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if Timer <> 0 then
    case CurPageID of
      wpWelcome: DoubleBuffer(WizardForm.WelcomePage);
      wpInstalling: DoubleBuffer(WizardForm.InstallingPage);
      wpFinished: DoubleBuffer(WizardForm.FinishedPage);
    end;
  if (CurPageID = wpFinished) and not WizardSilent then
  try
    ExtractTemporaryFile('chime.wav');
    PlaySound(ExpandConstant('{tmp}\chime.wav'), 0, $20003);  // SND_FILENAME, SND_ASYNC, SND_NODEFAULT
  except
    Log('No sound: ' + GetExceptionMessage);
  end;
end;

procedure DeinitializeSetup;
begin
  if Timer <> 0 then
    KillTimer(0, Timer);
end;

#ifdef LookOnly
procedure PretendToWork;
var
  I: Integer;
begin
  for I := 0 to 100 do
  begin
    CurInstallProgressChanged(I, 100);
    WizardForm.Refresh;
    Animate(0, 0, 0, 0);
    Sleep(60);
  end;
end;
#endif

{ ---------------------------------------------------------------- installing }

function ExePlaced: Boolean;
begin
  Result := JarvisExePlaced;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
#ifndef Test
  // A running Jarvis (for example the one that started this update) locks its files.
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM {#AppExe}', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(1000);
#endif
end;

#ifndef LookOnly
function PlaceExe(const Name, Folder: String): Boolean;
var
  Src, Dst: String;
  I: Integer;
begin
  ExtractTemporaryFile(Name);
  Src := ExpandConstant('{tmp}\') + Name;
  Dst := ExpandConstant(Folder) + '\' + Name;
  Result := False;
  for I := 1 to 90 do
  begin
    if CopyFile(Src, Dst, False) then
    begin
      Log(Format('%s placed on attempt %d.', [Name, I]));
      Result := True;
      Exit;
    end;
    Log(Format('%s copy attempt %d failed (antivirus probably still scanning it), retrying.', [Name, I]));
    Sleep(1000);
  end;
end;

procedure PlaceExeNow;
begin
  JarvisExePlaced := PlaceExe('llama-server.exe', '{app}\ai\engine') and PlaceExe('{#AppExe}', '{app}');
  if not JarvisExePlaced then
    SuppressibleMsgBox(CustomMessage('Blocked') + #13#10#13#10 + ExpandConstant('{app}'), mbError, MB_OK, IDOK);
end;
#endif

procedure EnableAutostart;
var
  Exe: String;
begin
  Exe := ExpandConstant('{app}\{#AppExe}');
  if RegWriteStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Jarvis', '"' + Exe + '" --background') then
    Exit;
  Log('Run key blocked (antivirus?), trying the Startup folder instead.');
  try
    CreateShellLink(ExpandConstant('{userstartup}\Jarvis.lnk'), 'J.A.R.V.I.S.', Exe, '--background',
                    ExpandConstant('{app}'), '', 0, SW_SHOWNORMAL);
  except
    Log('Startup shortcut blocked too, skipping start-with-Windows: ' + GetExceptionMessage);
  end;
end;

#ifndef Test
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    RegDeleteValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Run', 'Jarvis');
end;
#endif

procedure CurStepChanged(CurStep: TSetupStep);
begin
#ifndef Test
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('startup') then
    EnableAutostart;
#endif
end;
