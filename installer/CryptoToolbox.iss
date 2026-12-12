; Kripto Araç Kutusu — Windows kurulum betiği (Inno Setup 6)
;
; Önce exe'yi derleyin (python -m PyInstaller --noconfirm CryptoToolbox.spec), sonra:
;   "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" installer\CryptoToolbox.iss
; Çıktı: dist\CryptoToolbox-Setup.exe. Sürüm numarası depodaki VERSION dosyasından okunur.
;
; Yönetici izni istemez: kullanıcının kendi hesabına (%LOCALAPPDATA%\Programs) kurulur.
; Kalıcı veri (ayarlar, Pano) kurulum klasöründe değil kullanıcı profilinde durur; bu yüzden
; güncelleme ve kaldırma bu veriye dokunmaz.

#ifndef AppVersion
  #define VerFile FileOpen(AddBackslash(SourcePath) + "..\VERSION")
  #define AppVersion Trim(FileRead(VerFile))
  #expr FileClose(VerFile)
#endif
#define AppName "Kripto Araç Kutusu"
#define AppExe "CryptoToolbox.exe"

[Setup]
AppId={{B051EEEC-9730-4BF8-BF3C-64A12F2454E7}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Ahmet Süslü
AppPublisherURL=https://github.com/ahmetsuslu/crypto-toolbox
AppSupportURL=https://github.com/ahmetsuslu/crypto-toolbox/issues
AppUpdatesURL=https://github.com/ahmetsuslu/crypto-toolbox/releases
AppCopyright=Copyright (c) 2026 Ahmet Süslü
VersionInfoVersion={#AppVersion}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
OutputDir=..\dist
OutputBaseFilename=CryptoToolbox-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
turkish.AppRunningAsk=%1 şu anda açık. Kurulumun devam edebilmesi için kapatılacak (kaydedilmemiş girdiler kaybolabilir).%n%nKapatılsın mı?
english.AppRunningAsk=%1 is running. It will be closed so that setup can continue (unsaved input may be lost).%n%nClose it?
turkish.AppCloseCancelled=Kurulum iptal edildi: %1 açık.
english.AppCloseCancelled=Setup was cancelled: %1 is running.
turkish.AppCloseFailed=%1 kapatılamadı. Lütfen programı kapatıp kurulumu yeniden başlatın.
english.AppCloseFailed=%1 could not be closed. Please close it and run setup again.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\{#AppExe}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\assets\ctb-raw-bytes-LICENSE.txt"; DestDir: "{app}"; Flags: ignoreversion
; kurulumdan önce açık programı kapatan yardımcı (kurulmaz; bkz. PrepareToInstall)
Source: "close_app.ps1"; Flags: dontcopy

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
; Uygulamanın otomatik güncellemesi kurulumu /SILENT /RELAUNCH=1 ile başlatır: bitince program
; yeniden açılır.
Filename: "{app}\{#AppExe}"; Flags: nowait; Check: ShouldRelaunch

[Code]
var
  InstallDone: Boolean;

function ShouldRelaunch: Boolean;
begin
  Result := WizardSilent and (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;

{ Açık programı kapatan yardımcı (close_app.ps1). Dönüş: yardımcının çıkış kodu, çalıştırılamazsa -1. }
function RunCloseHelper(Mode: String): Integer;
var
  RC: Integer;
  Params: String;
begin
  Result := -1;
  Params := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -File "' +
            ExpandConstant('{tmp}\close_app.ps1') + '" ' + Mode + ' "' +
            ExpandConstant('{app}\{#AppExe}') + '"';
  if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Params, '', SW_HIDE,
          ewWaitUntilTerminated, RC) then
    Result := RC;
  Log('close_app.ps1 ' + Mode + ' -> ' + IntToStr(Result) + ' (' + Params + ')');
end;

{ Restart Manager'dan ÖNCE çalışır: bu kurulumun klasöründeki program açıksa (iki süreciyle
  birlikte) kapatılır. Etkileşimli kurulumda önce sorulur; sessiz kurulumda (otomatik güncelleme)
  sorulmaz. Yardımcı çalıştırılamazsa Restart Manager'ın kendi denetimine bırakılır. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  ExtractTemporaryFile('close_app.ps1');
  if RunCloseHelper('check') <> 2 then
    exit;
  if (not WizardSilent) and
     (MsgBox(FmtMessage(CustomMessage('AppRunningAsk'), ['{#AppName}']), mbConfirmation, MB_OKCANCEL) <> IDOK) then
  begin
    Result := FmtMessage(CustomMessage('AppCloseCancelled'), ['{#AppName}']);
    exit;
  end;
  if RunCloseHelper('close') <> 0 then
    Result := FmtMessage(CustomMessage('AppCloseFailed'), ['{#AppName}']);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssDone then
    InstallDone := True;
end;

{ Otomatik güncellemede kurulum iptal olursa (ör. dosya kullanımda) eski program
  '--update-failed' ile yeniden açılır; program kullanıcıya bunu bildirir. }
procedure DeinitializeSetup;
var
  OldExe: String;
  RC: Integer;
begin
  if (not InstallDone) and ShouldRelaunch then
  begin
    OldExe := ExpandConstant('{param:OLDEXE|}');
    Log('Update not completed; reopening previous program: ' + OldExe);
    if (OldExe <> '') and FileExists(OldExe) then
    begin
      if not Exec(OldExe, '--update-failed', ExtractFilePath(OldExe), SW_SHOWNORMAL, ewNoWait, RC) then
        Log('Could not reopen previous program: ' + SysErrorMessage(RC));
    end;
  end;
end;
