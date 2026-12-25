; Installateur Windows de Vision Lab (Inno Setup 6).
; Les poids externes DINOv2 sont téléchargés depuis GitHub Releases
; et leur SHA-256 est vérifié avant le début de la copie des fichiers.

#define MyAppName "Vision Lab"
#define MyAppVersion "1.0.1"
#define MyAppPublisher "Vision Lab"
#define MyAppURL "https://github.com/soirfaneabdallah/Vision-Lab"
#define MyAppExeName "VisionLab.exe"

#define DinoDataURL "https://github.com/soirfaneabdallah/Vision-Lab/releases/download/v1.0.0/dinov2_backbone.onnx.data"
#define DinoDataFile "dinov2_backbone.onnx.data"
#define DinoDataSHA256 "be262910b67687076ec54b9d21c08d4dd3a96a62478eeecc6c68082ce07611cc"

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
english.DeleteData=Also delete Vision Lab data (results and files in the default folder)?%n%nThis cannot be undone.
french.DownloadingDino=Téléchargement des poids DINOv2 (84 Mo) et vérification de leur intégrité...
english.DownloadingDino=Downloading DINOv2 weights (84 MB) and verifying integrity...

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Dossier complet produit par PyInstaller.
Source: "dist\VisionLab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; Fichier téléchargé dans {tmp} par PrepareToInstall et vérifié par SHA-256.
Source: "{tmp}\{#DinoDataFile}"; DestDir: "{app}\models"; Flags: external ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent

[Code]
var
  DeleteUserData: Boolean;
  DinoDownloadPath: String;

function OnDinoDownloadProgress(
  const Url, FileName: String;
  const Progress, ProgressMax: Int64
): Boolean;
begin
  WizardForm.StatusLabel.Caption := CustomMessage('DownloadingDino');

  if ProgressMax > 0 then
  begin
    WizardForm.ProgressGauge.Max := ProgressMax;
    WizardForm.ProgressGauge.Position := Progress;
  end;

  Result := True;
end;

{ Télécharge avant l'installation. Une erreur renvoyée ici permet à l'utilisateur
  de réessayer ou d'annuler sans laisser une installation partielle. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  DownloadedBytes: Int64;
  DownloadedFile: String;
begin
  Result := '';

  DownloadedFile := ExpandConstant('{tmp}\{#DinoDataFile}');

  try
    WizardForm.StatusLabel.Caption := CustomMessage('DownloadingDino');

    DownloadedBytes := DownloadTemporaryFile(
      '{#DinoDataURL}',
      '{#DinoDataFile}',
      '{#DinoDataSHA256}',
      @OnDinoDownloadProgress
    );

    if not FileExists(DownloadedFile) then
      RaiseException('Le fichier externe DINOv2 est absent après téléchargement.');

    if CompareText(GetSHA256OfFile(DownloadedFile), '{#DinoDataSHA256}') <> 0 then
      RaiseException('La vérification SHA-256 du fichier DINOv2 a échoué.');

    Log(Format(
      'DINOv2 external data prêt : %s (%d octets téléchargés).',
      [DownloadedFile, DownloadedBytes]
    ));
  except
    Result :=
      'Impossible de télécharger ou de vérifier les poids DINOv2.' + #13#10 +
      GetExceptionMessage + #13#10#13#10 +
      'Vérifiez votre connexion Internet puis réessayez.';
  end;
end;


{ Copie les poids vérifiés après la copie des fichiers PyInstaller. }
procedure CurStepChanged(CurStep: TSetupStep);
var
  Destination: String;
begin
  if CurStep = ssPostInstall then
  begin
    Destination := ExpandConstant('{app}\\models\\{#DinoDataFile}');

    if not FileCopy(DinoDownloadPath, Destination, True) then
      RaiseException(
        'Impossible d''installer le fichier externe DINOv2 dans le dossier models.'
      );

    Log('Poids externes DINOv2 installés et vérifiés : ' + Destination);
  end;
end;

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
