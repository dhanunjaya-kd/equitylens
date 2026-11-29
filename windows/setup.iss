#ifndef ReleaseTag
  #error ReleaseTag must be supplied
#endif
[Setup]
AppId=EquityLens.Windows.x64
AppName=EquityLens
AppVersion={#ReleaseTag}
DefaultDirName={localappdata}\Programs\EquityLens
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=..\dist
OutputBaseFilename=EquityLens-Setup-x64
Compression=lzma2
SolidCompression=yes
UninstallDisplayName=EquityLens
SetupIconFile=..\assets\equitylens.ico
UninstallDisplayIcon={app}\EquityLens.ico

[Files]
Source: "..\dist\payload\*"; DestDir: "{app}\versions\{#ReleaseTag}"; Flags: recursesubdirs createallsubdirs onlyifdoesntexist
Source: "EquityLens.vbs"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\assets\equitylens.ico"; DestDir: "{app}"; DestName: "EquityLens.ico"; Flags: ignoreversion

[Icons]
Name: "{autodesktop}\EquityLens"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\EquityLens.vbs"""; IconFilename: "{app}\EquityLens.ico"
Name: "{autoprograms}\EquityLens"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\EquityLens.vbs"""; IconFilename: "{app}\EquityLens.ico"
Name: "{userstartup}\EquityLens"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\EquityLens.vbs"" /background"; IconFilename: "{app}\EquityLens.ico"; Check: MigratingStartup

[UninstallDelete]
; App versions and pointers only. Your data stays: the "profile" folder here, or your own EquityLens folder.
Type: filesandordirs; Name: "{app}\versions"
Type: files; Name: "{app}\current.txt"

[Run]
Filename: "{sys}\wscript.exe"; Parameters: """{app}\EquityLens.vbs"""; Description: "Open EquityLens"; Flags: postinstall nowait skipifsilent

[Code]
var
  Choice: TInputOptionWizardPage;
  Legacy: TInputDirWizardPage;

procedure InitializeWizard;
begin
  Choice := CreateInputOptionPage(wpWelcome, 'Your EquityLens data', 'Choose a profile for this installation.',
    'If you already use EquityLens on this laptop, finish any running scans and stop the old server first.', True, False);
  Choice.Add('Start with a new profile');
  Choice.Add('Use my existing EquityLens data');
  Choice.SelectedValueIndex := 0;
  Legacy := CreateInputDirPage(Choice.ID, 'Existing EquityLens profile', 'Where is your current EquityLens project?',
    'Select the project folder containing EquityLens.vbs. The new app will continue using its database and settings.', False, '');
  Legacy.Add('Existing EquityLens folder');
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if (PageID = Choice.ID) or (PageID = Legacy.ID) then
    Result := FileExists(AddBackslash(WizardDirValue) + 'profile.txt') or
      ((PageID = Legacy.ID) and (Choice.SelectedValueIndex = 0));
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = Legacy.ID) and
    not FileExists(AddBackslash(Legacy.Values[0]) + 'backend\run.py') then begin
    MsgBox('Select the EquityLens project folder containing backend\run.py.', mbError, MB_OK);
    Result := False;
  end;
end;

function MigratingStartup: Boolean;
var Link, Shell: Variant; Name, Args: String;
begin
  Result := False;
  if (Choice.SelectedValueIndex <> 1) or (Legacy.Values[0] = '') then Exit;
  Name := ExpandConstant('{userstartup}\EquityLens.lnk');
  if not FileExists(Name) then Exit;
  Shell := CreateOleObject('WScript.Shell');
  Link := Shell.CreateShortcut(Name);
  Args := Link.Arguments;
  Result := CompareText(Args, '"' + AddBackslash(Legacy.Values[0]) + 'EquityLens.vbs" /background') = 0;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var P, Root: String; Lines: TArrayOfString;
begin
  if CurStep = ssPostInstall then begin
    Root := ExpandConstant('{app}\');
    P := '';
    if Choice.SelectedValueIndex = 1 then P := Legacy.Values[0];
    if P <> '' then P := AddBackslash(P) + 'backend';
    SetArrayLength(Lines, 1);
    Lines[0] := P;
    if not FileExists(Root + 'profile.txt') then
      if not SaveStringsToUTF8FileWithoutBOM(Root + 'profile.txt', Lines, False) then RaiseException('Could not save profile location');
    { Always start the version this installer just put in place, also when installing over an older one. }
    if not SaveStringToFile(Root + 'current.txt', '{#ReleaseTag}', False) then RaiseException('Could not activate release');
  end;
end;
