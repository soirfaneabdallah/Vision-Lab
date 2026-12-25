; =============================================================================
; VisionLab_Setup.iss
; Installateur Windows de Vision Lab
; Compatible Inno Setup 6.x
; A placer a la racine du projet
; =============================================================================

#define MyAppName "Vision Lab"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Vision Lab"
#define MyAppURL "https://github.com/soirfaneabdallah/Vision-Lab"
#define MyAppExeName "VisionLab.exe"

; Vérification préalable de l'exécutable généré par PyInstaller.
#ifnexist "dist\VisionLab.exe"
  #error dist\VisionLab.exe est introuvable. Lancez d'abord pyinstaller VisionLab.spec depuis la racine du projet.
#endif

; Vérification de l'icône.
#ifnexist "assets\logos\icon.ico"
  #error Le fichier assets\logos\icon.ico est introuvable.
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

; Installation individuelle, sans droits administrateur.
DefaultDirName={localappdata}\Programs\Vision Lab
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest

; Conservation du chemin lors des mises à niveau.
UsePreviousAppDir=yes
UsePreviousGroup=yes

; Interface.
WizardStyle=modern
DisableProgramGroupPage=yes
DisableDirPage=no
DisableWelcomePage=no
DisableReadyPage=no
DisableFinishedPage=no
ShowLanguageDialog=auto
LanguageDetectionMethod=uilanguage

; Architecture : Windows x64.
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64

; Fermeture de l'application pendant une mise à niveau.
CloseApplications=yes
RestartApplications=no
Uninstallable=yes

; Version des informations Windows.
VersionInfoVersion=1.0.0.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Installateur de Vision Lab
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}

; Icônes.
SetupIconFile=assets\logos\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}

; Compression.
OutputDir=dist\installer
OutputBaseFilename=VisionLab_Setup_v{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes

; =============================================================================
; LANGUES
; =============================================================================

[Languages]

Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Messages]

french.WelcomeLabel2=Cet assistant va installer [name/ver] sur votre ordinateur.%n%nVision Lab est une plateforme de vision par ordinateur pour l'analyse de la biodiversité marine et des déchets aquatiques.
english.WelcomeLabel2=This will install [name/ver] on your computer.%n%nVision Lab is a computer vision platform for analysing marine biodiversity and aquatic waste.

; =============================================================================
; MESSAGES PERSONNALISES
; =============================================================================

[CustomMessages]

french.DeleteData=Voulez-vous également supprimer les données de Vision Lab ?%n%nCela inclut les résultats, les sessions, les historiques et les fichiers générés.%n%nCette action est définitive. Choisissez Non pour les conserver.
english.DeleteData=Do you also want to delete Vision Lab user data?%n%nThis includes results, sessions, history and generated files.%n%nThis action cannot be undone. Choose No to keep them.

; =============================================================================
; OPTIONS D'INSTALLATION
; =============================================================================

[Tasks]

Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

; =============================================================================
; FICHIERS DE L'APPLICATION
; =============================================================================

[Files]

; Exécutable principal.
Source: "dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

; Modèles d'intelligence artificielle.
Source: "models\*"; DestDir: "{app}\models"; Excludes: ".cache\*"; Flags: ignoreversion recursesubdirs createallsubdirs

; Ressources graphiques.
Source: "assets\*"; DestDir: "{app}\assets"; Flags: ignoreversion recursesubdirs createallsubdirs

; Documentation.
Source: "README.md"; DestDir: "{app}"; Flags: ignoreversion skipifsourcedoesntexist

; =============================================================================
; RACCOURCIS
; =============================================================================

[Icons]

; Menu Démarrer.
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"

; Bureau : facultatif.
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

; Désinstallation.
Name: "{group}\Désinstaller {#MyAppName}"; Filename: "{uninstallexe}"

; =============================================================================
; LANCEMENT APRÈS INSTALLATION
; =============================================================================

[Run]

Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent

; =============================================================================
; CODE INNO SETUP
; =============================================================================



var
  DeleteUserData: Boolean;


; ---------------------------------------------------------------------------
; CHEMIN DES DONNÉES UTILISATEUR
; ---------------------------------------------------------------------------

function DataDirectory(): String;
begin
  Result := ExpandConstant('{localappdata}\Vision Lab');
end;


; ---------------------------------------------------------------------------
; CRÉATION DES DOSSIERS DE DONNÉES
; ---------------------------------------------------------------------------

procedure CurStepChanged(CurStep: TSetupStep);
var
  BaseDirectory: String;
begin
  if CurStep = ssPostInstall then
  begin
    BaseDirectory := DataDirectory();

    ForceDirectories(BaseDirectory);
    ForceDirectories(BaseDirectory + '\output');
    ForceDirectories(BaseDirectory + '\sessions');
    ForceDirectories(BaseDirectory + '\history');
    ForceDirectories(BaseDirectory + '\logs');
  end;
end;


; ---------------------------------------------------------------------------
; CONFIRMATION AVANT DÉSINSTALLATION
; ---------------------------------------------------------------------------

function InitializeUninstall(): Boolean;
begin
  Result := True;
  DeleteUserData := False;

  ; En désinstallation silencieuse, les données sont conservées.
  if (not UninstallSilent) and DirExists(DataDirectory()) then
  begin
    DeleteUserData :=
      (MsgBox(
        CustomMessage('DeleteData'),
        mbConfirmation,
        MB_YESNO or MB_DEFBUTTON2
      ) = IDYES);
  end;
end;


; ---------------------------------------------------------------------------
; SUPPRESSION DES DONNÉES APRÈS DÉSINSTALLATION
; ---------------------------------------------------------------------------

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DeleteUserData then
  begin
    if DirExists(DataDirectory()) then
      DelTree(DataDirectory(), True, True, True);
  end;
end;