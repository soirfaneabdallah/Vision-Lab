; Vision Lab - Installateur Windows professionnel
; Le dossier dist\\VisionLab est autonome : tous les modèles intégrés,
; y compris dinov2_backbone.onnx.data, ont été vérifiés par build_exe.ps1.
; L'installation elle-même fonctionne hors ligne.

#ifndef MyAppVersion
  #define MyAppVersion "1.0.1"
#endif

#define MyAppName "Vision Lab"
#define MyAppPublisher "Vision Lab"
#define MyAppURL "https://github.com/soirfaneabdallah/Vision-Lab"
#define MyAppExeName "VisionLab.exe"

#ifnexist "dist\\VisionLab\\VisionLab.exe"
  #error "dist\\VisionLab\\VisionLab.exe est introuvable. Lancez d'abord .\\build_exe.ps1."
#endif

#ifnexist "dist\\VisionLab\\models\\dinov2_backbone.onnx.data"
  #error "Le fichier models\\dinov2_backbone.onnx.data est absent du bundle. Relancez .\\build_exe.ps1."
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
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Plateforme de vision par ordinateur pour la biodiversité marine et l'analyse des déchets
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoVersion={#MyAppVersion}.0

; Installation par utilisateur : aucun droit administrateur n'est exigé.
PrivilegesRequired=lowest
DefaultDirName={autopf}\\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
DisableDirPage=no
DisableWelcomePage=no
UsePreviousAppDir=yes
UsePreviousTasks=yes
AllowNoIcons=yes
MinVersion=10.0

#if Ver >= EncodeVer(6,3,0)
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#else
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
#endif

WizardStyle=modern
ShowLanguageDialog=auto
SetupIconFile=assets\\logos\\icon.ico
UninstallDisplayIcon={app}\\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
CloseApplications=yes
RestartApplications=no

OutputDir=dist\\installer
OutputBaseFilename=VisionLab_Setup_v{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]
french.WelcomeLabel2=Cet assistant installe [name/ver] sur votre ordinateur.%n%nVision Lab réunit des outils de vision par ordinateur pour l'analyse de la biodiversité marine et la classification des déchets.%n%nL'installation des modèles intégrés ne nécessite aucune connexion Internet.
english.WelcomeLabel2=This wizard installs [name/ver] on your computer.%n%nVision Lab provides computer-vision tools for marine biodiversity analysis and waste classification.%n%nInstalling the bundled models does not require an Internet connection.

[CustomMessages]
french.DeleteData=Supprimer également les données locales de Vision Lab (modèles téléchargés, projets, annotations, résultats et journaux) ?%n%nCette opération est définitive. Choisissez Non pour conserver vos données.
english.DeleteData=Also remove local Vision Lab data (downloaded models, projects, annotations, results and logs)?%n%nThis operation cannot be undone. Choose No to keep your data.
french.LaunchDescription=Lancer Vision Lab
english.LaunchDescription=Launch Vision Lab

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; Copie complète du bundle PyInstaller, ressources, bibliothèques natives et modèles compris.
Source: "dist\\VisionLab\\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\\{#MyAppName}"; Filename: "{app}\\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\\{#MyAppName}"; Filename: "{app}\\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon
Name: "{group}\\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\\{#MyAppExeName}"; Description: "{cm:LaunchDescription}"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent

[Code]
var
  DeleteUserData: Boolean;

function DataDirectory(): String;
begin
  Result := ExpandConstant('{localappdata}\\Vision Lab');
end;

function InitializeUninstall(): Boolean;
begin
  Result := True;
  DeleteUserData := False;

  if (not UninstallSilent) and DirExists(DataDirectory()) then
    DeleteUserData := MsgBox(
      CustomMessage('DeleteData'),
      mbConfirmation,
      MB_YESNO or MB_DEFBUTTON2
    ) = IDYES;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DeleteUserData then
  begin
    Log('Suppression des données utilisateur : ' + DataDirectory());
    DelTree(DataDirectory(), True, True, True);
  end;
end;
