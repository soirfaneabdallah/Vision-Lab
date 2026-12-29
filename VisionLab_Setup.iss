; ============================================================================
; VISION LAB — INSTALLATEUR WINDOWS PROFESSIONNEL
; Inno Setup 6.6+ ou 7 — placer ce fichier à la racine du projet.
;
; Construction complète de l'application et de l'installateur :
;   powershell -ExecutionPolicy Bypass -File .\build.ps1
;
; Compilation seule de l'installateur à partir de dist\VisionLab :
;   powershell -ExecutionPolicy Bypass -File .\build_installer.ps1 -Version 1.0.1
; Ressources attendues :
;   assets\logos\icon.ico
;   assets\logos\installer-small.bmp
;   assets\logos\installer-panel.bmp
;   dist\VisionLab\VisionLab.exe
; Le panneau latéral reprend la composition du splash_screen.py : emblème,
; couleurs et typographie Vision Lab. Les mêmes images servent aux thèmes clair/sombre.
; ============================================================================

#pragma code_page 65001

#define MyAppName "Vision Lab"
#ifndef MyAppVersion
  #define MyAppVersion "1.0.1"
#endif
#define MyAppPublisher "Vision Lab"
#define MyAppURL "https://github.com/soirfaneabdallah/Vision-Lab"
#define MyAppExeName "VisionLab.exe"
#define MyAppDataFolder "Vision Lab"
#define MyAppIcon "assets\logos\icon.ico"
#define MyAppSmallImage "assets\logos\installer-small.bmp"
#define MyAppPanelImage "assets\logos\installer-panel.bmp"

; ---------------------------------------------------------------------------
; Vérifications des fichiers nécessaires avant compilation.
; ---------------------------------------------------------------------------
#ifnexist "dist\VisionLab\VisionLab.exe"
  #error "dist\VisionLab\VisionLab.exe est introuvable. Lancez d'abord : pyinstaller VisionLab.spec"
#endif

#ifnexist "assets\logos\icon.ico"
  #error "Logo manquant : assets\logos\icon.ico"
#endif

#ifnexist "assets\logos\installer-small.bmp"
  #error "Logo d'en-tête manquant : exécutez prepare_installer_assets.ps1."
#endif

#ifnexist "assets\logos\installer-panel.bmp"
  #error "Panneau de marque manquant : exécutez prepare_installer_assets.ps1."
#endif

; ---------------------------------------------------------------------------
; CONFIGURATION PRINCIPALE
; ---------------------------------------------------------------------------
[Setup]
; Identifiant permanent : ne pas le modifier pour les mises à jour.
AppId={{8A6F3E2C-4B5D-4E2A-9F1C-3A7B9C8D4E2F}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}/releases

VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription={#MyAppName} — Installateur Windows
VersionInfoProductName={#MyAppName}
VersionInfoProductVersion={#MyAppVersion}
VersionInfoVersion={#MyAppVersion}.0
VersionInfoCopyright=Copyright (C) {#MyAppPublisher}

; Installation par utilisateur : aucun droit administrateur requis.
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
DisableProgramGroupPage=yes
DisableTasksPage=no
DisableDirPage=no
DisableWelcomePage=no
UsePreviousAppDir=yes

; Cible Windows 64 bits (x64 et systèmes x64 compatibles).
#if Ver >= EncodeVer(6,3,0)
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
#else
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
#endif

; ---------------------------------------------------------------------------
; IDENTITÉ VISUELLE — INSPIRÉE DU SPLASH SCREEN VISION LAB
; Le panneau vertical apparaît sur l'accueil et la page de fin.
; Le petit emblème personnalisé reste visible en haut à droite des autres pages.
; Aucun bitmap intégré par défaut d'Inno Setup n'est utilisé.
; ---------------------------------------------------------------------------
WizardSizePercent=100
#if Ver >= EncodeVer(6,6,0)
WizardStyle=modern dynamic polar includetitlebar
WizardImageFile={#MyAppPanelImage}
WizardImageFileDynamicDark={#MyAppPanelImage}
WizardImageBackColor=none
WizardImageBackColorDynamicDark=none
WizardSmallImageFile={#MyAppSmallImage}
WizardSmallImageFileDynamicDark={#MyAppSmallImage}
WizardSmallImageBackColor=none
WizardSmallImageBackColorDynamicDark=none
#else
WizardStyle=modern
WizardImageFile={#MyAppPanelImage}
WizardImageBackColor=none
WizardSmallImageFile={#MyAppSmallImage}
WizardSmallImageBackColor=none
#endif

; L'ICO officiel sert à l'exécutable Setup, au désinstalleur et à Windows.
SetupIconFile={#MyAppIcon}
UninstallDisplayIcon={app}\VisionLab.ico
UninstallDisplayName={#MyAppName} {#MyAppVersion}

; Typographie et proportions de l'assistant.
DefaultDialogFontName=Segoe UI
WizardKeepAspectRatio=yes
WizardImageStretch=yes

; Comportement de l'installation.
CloseApplications=yes
RestartApplications=no
SetupLogging=yes
AllowCancelDuringInstall=yes
Uninstallable=yes

; Fichier final.
OutputDir=dist\installer
OutputBaseFilename=VisionLab_Setup_v{#MyAppVersion}
Compression=lzma2/max
SolidCompression=yes

; ---------------------------------------------------------------------------
; TYPOGRAPHIE PAR LANGUE
; ---------------------------------------------------------------------------
[LangOptions]
DialogFontName=Segoe UI
DialogFontSize=9
WelcomeFontName=Segoe UI
WelcomeFontSize=12

; ---------------------------------------------------------------------------
; LANGUES
; ---------------------------------------------------------------------------
[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

; ---------------------------------------------------------------------------
; TEXTES DE MARQUE — français et anglais
; ---------------------------------------------------------------------------
[CustomMessages]
french.WelcomeTitle=Bienvenue dans Vision Lab
english.WelcomeTitle=Welcome to Vision Lab

french.WelcomeDescription=Classification des déchets ménagers, identification et suivi vidéo.
english.WelcomeDescription=Household waste classification, identification and video tracking.

french.ReadyMessage=Tout est prêt. Cliquez sur Installer pour copier Vision Lab et ses ressources sur votre ordinateur.
english.ReadyMessage=Everything is ready. Select Install to copy Vision Lab and its resources to your computer.

french.FinishedHeading=Vision Lab est installé
english.FinishedHeading=Vision Lab has been installed
french.FinishedMessage=Vision Lab a été installé correctement.%n%nVous pouvez maintenant lancer l'application depuis le menu Démarrer ou le raccourci du bureau.
english.FinishedMessage=Vision Lab was installed successfully.%n%nYou can now start the application from the Start menu or the desktop shortcut.

french.DesktopShortcut=Créer un raccourci sur le Bureau (facultatif)
english.DesktopShortcut=Create a desktop shortcut (optional)
french.ShortcutGroup=Options facultatives :
english.ShortcutGroup=Optional options:

french.UninstallTitle=Désinstallation de Vision Lab
english.UninstallTitle=Uninstalling Vision Lab
french.UninstallDescription=Suppression de l'application Vision Lab de cet ordinateur.
english.UninstallDescription=Removing the Vision Lab application from this computer.

french.DeleteData=Souhaitez-vous également supprimer les données et paramètres de Vision Lab (modèles téléchargés, projets, annotations, résultats, journaux et préférences) ?%n%nCette opération est définitive. Choisissez Non pour conserver vos données.
english.DeleteData=Do you also want to delete Vision Lab data and settings (downloaded models, projects, annotations, results, logs and preferences)?%n%nThis action cannot be undone. Choose No to keep your data.

french.DeleteDataFailed=Certains fichiers de données n'ont pas pu être supprimés. Ils peuvent être utilisés par une autre application ou protégés par Windows.
english.DeleteDataFailed=Some data files could not be deleted. They may be in use by another application or protected by Windows.

; ---------------------------------------------------------------------------
; TÂCHES FACULTATIVES
; ---------------------------------------------------------------------------
[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopShortcut}"; GroupDescription: "{cm:ShortcutGroup}"; Flags: unchecked

; ---------------------------------------------------------------------------
; FICHIERS : application PyInstaller complète + logo ICO officiel.
; ---------------------------------------------------------------------------
[Files]
Source: "dist\VisionLab\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#MyAppIcon}"; DestDir: "{app}"; DestName: "VisionLab.ico"; Flags: ignoreversion

; ---------------------------------------------------------------------------
; RACCOURCIS : icône du produit, jamais l'icône générique d'Inno Setup.
; ---------------------------------------------------------------------------
[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\VisionLab.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; IconFilename: "{app}\VisionLab.ico"; Tasks: desktopicon
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"; IconFilename: "{app}\VisionLab.ico"

; ---------------------------------------------------------------------------
; LANCEMENT APRÈS INSTALLATION
; ---------------------------------------------------------------------------
[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; WorkingDir: "{app}"; Flags: postinstall nowait skipifsilent

; ---------------------------------------------------------------------------
; PERSONNALISATION DE L'ASSISTANT ET DU DÉSINSTALLEUR
; ---------------------------------------------------------------------------
[Code]
var
  DeleteUserData: Boolean;

procedure ApplyWizardBranding;
begin
  { Police générale et titres. }
  WizardForm.Font.Name := 'Segoe UI';

  WizardForm.WelcomeLabel1.Font.Name := 'Segoe UI';
  WizardForm.WelcomeLabel1.Font.Style := [fsBold];
  WizardForm.WelcomeLabel1.WordWrap := True;
  WizardForm.WelcomeLabel1.Caption := CustomMessage('WelcomeTitle');
  WizardForm.AdjustLabelHeight(WizardForm.WelcomeLabel1);

  WizardForm.WelcomeLabel2.Font.Name := 'Segoe UI';
  WizardForm.WelcomeLabel2.WordWrap := True;
  WizardForm.WelcomeLabel2.Caption := CustomMessage('WelcomeDescription');
  WizardForm.WelcomeLabel2.Top := WizardForm.WelcomeLabel1.Top +
    WizardForm.WelcomeLabel1.Height + ScaleY(8);
  WizardForm.AdjustLabelHeight(WizardForm.WelcomeLabel2);

  WizardForm.PageNameLabel.Font.Name := 'Segoe UI';
  WizardForm.PageNameLabel.Font.Style := [fsBold];

  WizardForm.PageDescriptionLabel.Font.Name := 'Segoe UI';
  WizardForm.PageDescriptionLabel.WordWrap := True;
  WizardForm.AdjustLabelHeight(WizardForm.PageDescriptionLabel);

  WizardForm.ReadyLabel.Font.Name := 'Segoe UI';
  WizardForm.ReadyLabel.WordWrap := True;
  WizardForm.ReadyLabel.Caption := CustomMessage('ReadyMessage');
  WizardForm.AdjustLabelHeight(WizardForm.ReadyLabel);
  WizardForm.ReadyMemo.Top := WizardForm.ReadyLabel.Top +
    WizardForm.ReadyLabel.Height + ScaleY(8);
  WizardForm.ReadyMemo.Height := WizardForm.NextButton.Top -
    WizardForm.ReadyMemo.Top - ScaleY(12);

  WizardForm.FinishedHeadingLabel.Font.Name := 'Segoe UI';
  WizardForm.FinishedHeadingLabel.Font.Style := [fsBold];
  WizardForm.FinishedHeadingLabel.Caption := CustomMessage('FinishedHeading');
  WizardForm.AdjustLabelHeight(WizardForm.FinishedHeadingLabel);

  WizardForm.FinishedLabel.Font.Name := 'Segoe UI';
  WizardForm.FinishedLabel.WordWrap := True;
  WizardForm.FinishedLabel.Caption := CustomMessage('FinishedMessage');
  WizardForm.FinishedLabel.Top := WizardForm.FinishedHeadingLabel.Top +
    WizardForm.FinishedHeadingLabel.Height + ScaleY(8);
  WizardForm.AdjustLabelHeight(WizardForm.FinishedLabel);
  if WizardForm.RunList.Visible then
    WizardForm.RunList.Top := WizardForm.FinishedLabel.Top +
      WizardForm.FinishedLabel.Height + ScaleY(12);

  { Boutons cohérents avec la typographie de l'application. }
  WizardForm.NextButton.Font.Name := 'Segoe UI';
  WizardForm.NextButton.Font.Style := [fsBold];
  WizardForm.BackButton.Font.Name := 'Segoe UI';
  WizardForm.CancelButton.Font.Name := 'Segoe UI';

end;

procedure InitializeWizard;
begin
  ApplyWizardBranding;
end;

function DataDirectory: String;
begin
  Result := ExpandConstant('{localappdata}\{#MyAppDataFolder}');
end;

function InitializeUninstall: Boolean;
begin
  Result := True;
  DeleteUserData := False;

  { Ne jamais afficher de question interactive en mode silencieux. }
  if (not UninstallSilent) and DirExists(DataDirectory()) then
  begin
    DeleteUserData :=
      MsgBox(CustomMessage('DeleteData'), mbConfirmation,
        MB_YESNO or MB_DEFBUTTON2) = IDYES;
  end;
end;

procedure InitializeUninstallProgressForm;
begin
  UninstallProgressForm.Font.Name := 'Segoe UI';
  UninstallProgressForm.PageNameLabel.Font.Name := 'Segoe UI';
  UninstallProgressForm.PageNameLabel.Font.Style := [fsBold];
  UninstallProgressForm.PageNameLabel.Caption := CustomMessage('UninstallTitle');

  UninstallProgressForm.PageDescriptionLabel.Font.Name := 'Segoe UI';
  UninstallProgressForm.PageDescriptionLabel.Caption := CustomMessage('UninstallDescription');

end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DeleteUserData then
  begin
    if not DelTree(DataDirectory(), True, True, True) then
      MsgBox(CustomMessage('DeleteDataFailed'), mbError, MB_OK);

    { Qt QSettings utilise ces deux emplacements HKCU pour les préférences. }
    RegDeleteKeyIncludingSubkeys(HKCU, 'Software\VisionLab\Settings');
    RegDeleteKeyIncludingSubkeys(HKCU, 'Software\VisionLab\Vision Lab');
  end;
end;
