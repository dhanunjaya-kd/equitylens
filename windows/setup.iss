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

[Files]
Source: "..\dist\payload\*"; DestDir: "{app}\versions\{#ReleaseTag}"; Flags: recursesubdirs createallsubdirs onlyifdoesntexist
Source: "EquityLens.vbs"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autodesktop}\EquityLens"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\EquityLens.vbs"""
Name: "{autoprograms}\EquityLens"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\EquityLens.vbs"""

[Run]
Filename: "{sys}\wscript.exe"; Parameters: """{app}\EquityLens.vbs"""; Description: "Open EquityLens"; Flags: postinstall nowait skipifsilent

[Code]
var
  Legacy: TInputDirWizardPage;

procedure InitializeWizard;
begin
  Legacy := CreateInputDirPage(wpWelcome, 'Existing EquityLens profile', 'Already use EquityLens on this laptop?',
    'To keep your data, stop the old server and select the project folder containing EquityLens.vbs. Leave blank for a new profile.', False, '');
  Legacy.Add('Existing EquityLens folder (optional)');
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if PageID = Legacy.ID then
    Result := FileExists(AddBackslash(WizardDirValue) + 'profile.txt');
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = Legacy.ID) and (Legacy.Values[0] <> '') and
    not FileExists(AddBackslash(Legacy.Values[0]) + 'backend\run.py') then begin
    MsgBox('Select the EquityLens project folder containing backend\run.py.', mbError, MB_OK);
    Result := False;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var P, Root: String; Lines: TArrayOfString;
begin
  if CurStep = ssPostInstall then begin
    Root := ExpandConstant('{app}\');
    P := Legacy.Values[0];
    if P <> '' then P := AddBackslash(P) + 'backend';
    SetArrayLength(Lines, 1);
    Lines[0] := P;
    if not FileExists(Root + 'profile.txt') then
      if not SaveStringsToUTF8FileWithoutBOM(Root + 'profile.txt', Lines, False) then RaiseException('Could not save profile location');
    if not FileExists(Root + 'current.txt') then
      if not SaveStringToFile(Root + 'current.txt', '{#ReleaseTag}', False) then RaiseException('Could not activate release');
  end;
end;
