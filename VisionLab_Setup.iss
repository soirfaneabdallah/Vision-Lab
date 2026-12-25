; Installateur Windows de Vision Lab (Inno Setup 6). A placer a la racine du projet.
; Aucune ligne ne doit commencer par #13#10 : le preprocesseur y verrait une directive.

#define MyAppName "Vision Lab"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Vision Lab"
#define MyAppURL "https://github.com/soirfaneabdallah/Vision-Lab"
#define MyAppExeName "VisionLab.exe"

#ifnexist "dist\VisionLab\VisionLab.exe"
  #error dist\VisionLab\VisionLab.exe est introuvable : lancez d'abord "pyinstaller VisionLab.spec"
#endif

[Setup]
; Identifiant permanent : ne jamais le modifier entre les versions.
AppId={{8A6F3E2C-4B5D-4E2A-9F1C-3A7B9C8D4E2F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases
VersionInfoVersion={#MyAppVersion}.0

; Installation par utilisateur, sans droits administrateur.
PrivilegesRequired=lowest
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableDirPage=no
DisableWelcomePage=no
#if Ver >= EncodeVer(6,3,0)
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#else
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
#endif

WizardStyle=modern
ShowLanguageDialog=auto
SetupIconFile=assets\logos\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
CloseApplications=yes
RestartApplications=no

OutputDir=dist\installer
OutputBaseFilename=VisionLab_Setup_v{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
french.WelcomeLabel2=Cet assistant va installer [name/ver] sur votre ordinateur.%n%nVision Lab est une plateforme de vision par ordinateur pour l'analyse de la biodiversité marine et des déchets aquatiques.
english.WelcomeLabel2=This will install [name/ver] on your computer.%n%nVision Lab is a computer vision platform for analysing marine biodiversity and aquatic waste.

[CustomMessages]
french.DeleteData=Supprimer aussi les données de Vision Lab (résultats et fichiers du dossier par défaut) ?%n%nCette action est définitive. Choisissez Non pour les conserver.
english.DeleteData=Also delete Vision Lab data (results and files in the default folder)?%n%nThis cannot be undone. Choose No to keep them.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Dossier complet produit par PyInstaller (modeles et ressources inclus).
Source: "dist\VisionLab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent

[Code]
var
  DeleteUserData: Boolean;

{ Meme dossier que celui utilise par l'application : "Vision Lab", avec espace. }
function DataDirectory(): String;
begin
  Result := ExpandConstant('{localappdata}\Vision Lab');
end;

function InitializeUninstall(): Boolean;
begin
  Result := True;
  DeleteUserData := False;
  if (not UninstallSilent) and DirExists(DataDirectory()) then
    DeleteUserData := MsgBox(CustomMessage('DeleteData'), mbConfirmation,
      MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DeleteUserData then
    DelTree(DataDirectory(), True, True, True);
end;
