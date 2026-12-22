; Instalador de Windows (Inno Setup 6). La CI lo compila con APP_VERSION en el entorno:
;   iscc empaquetado\instalador.iss      -> dist\Descargador-Setup.exe
; Instala por usuario (sin permisos de administrador) en %LOCALAPPDATA%\Programs, de
; modo que la propia app pueda actualizarse. Los datos del usuario viven en otra
; carpeta y la instalación o la actualización no los toca.
#define AppVer GetEnv("APP_VERSION")
#if AppVer == ""
  #define AppVer "0.0.0"
#endif

[Setup]
AppId={{B7E1C3A4-5D2F-4E8A-9C61-3F0A7D2B94E5}
AppName=Descargador
AppVersion={#AppVer}
AppPublisher=Kev
DefaultDirName={localappdata}\Programs\Descargador
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Descargador-Setup
SetupIconFile=..\assets\app-icon.ico
UninstallDisplayIcon={app}\descargador.exe
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un icono en el escritorio"; GroupDescription: "Accesos directos:"

[Files]
Source: "..\dist\descargador\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autodesktop}\Descargador"; Filename: "{app}\descargador.exe"; Tasks: desktopicon
Name: "{autoprograms}\Descargador"; Filename: "{app}\descargador.exe"

[Run]
Filename: "{app}\descargador.exe"; Description: "Abrir Descargador"; Flags: nowait postinstall; Check: ShouldLaunch

[Code]
function OpenProcess(Access: Cardinal; Inherit: Boolean; Pid: Cardinal): Cardinal;
  external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Handle: Cardinal; Millis: Cardinal): Cardinal;
  external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Handle: Cardinal): Boolean;
  external 'CloseHandle@kernel32.dll stdcall';

// La actualización pasa /WAITPID=n,m con los procesos de la app (ventana y API):
// se espera a que terminen para no copiar archivos que aún están en uso.
procedure WaitForProcesses(List: String);
var
  Part: String;
  Comma, Pid: Integer;
  Handle: Cardinal;
begin
  while List <> '' do
  begin
    Comma := Pos(',', List);
    if Comma = 0 then
    begin
      Part := List;
      List := '';
    end
    else
    begin
      Part := Copy(List, 1, Comma - 1);
      List := Copy(List, Comma + 1, Length(List));
    end;
    Pid := StrToIntDef(Trim(Part), 0);
    if Pid > 0 then
    begin
      Handle := OpenProcess($00100000, False, Pid); // SYNCHRONIZE
      if Handle <> 0 then
      begin
        WaitForSingleObject(Handle, 90000);
        CloseHandle(Handle);
      end;
    end;
  end;
end;

function InitializeSetup: Boolean;
begin
  WaitForProcesses(ExpandConstant('{param:WAITPID|}'));
  Result := True;
end;

function ShouldLaunch: Boolean;
begin
  // Instalación normal: casilla final. Silenciosa: solo si lo pide la actualización.
  Result := (not WizardSilent) or (ExpandConstant('{param:RELAUNCH|0}') = '1');
end;
