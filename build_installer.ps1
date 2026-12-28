[CmdletBinding()]
param(
    [ValidatePattern('^\d+\.\d+\.\d+$')]
    [string]$Version = "1.0.1",
    [switch]$Rebuild
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  VISION LAB - GENERATION DE L'INSTALLATEUR WINDOWS" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

$AppDirectory = Join-Path $Root "dist\VisionLab"
$ExecutablePath = Join-Path $AppDirectory "VisionLab.exe"
$IssPath = Join-Path $Root "VisionLab_Setup.iss"

if (-not (Test-Path $IssPath -PathType Leaf)) {
    throw "Fichier Inno Setup introuvable : VisionLab_Setup.iss."
}

# Génère les panneaux bitmap depuis le véritable logo ICO si nécessaire.
$SmallArtwork = Join-Path $Root "assets\\logos\\installer-small.bmp"
$PanelArtwork = Join-Path $Root "assets\\logos\\installer-panel.bmp"
if (-not (Test-Path $SmallArtwork -PathType Leaf) -or -not (Test-Path $PanelArtwork -PathType Leaf)) {
    $ArtworkScript = Join-Path $Root "prepare_installer_assets.ps1"
    if (-not (Test-Path $ArtworkScript -PathType Leaf)) {
        throw "Le générateur de visuels de l'installateur est absent : $ArtworkScript."
    }
    Write-Host "Préparation de l'identité visuelle de l'installateur..." -ForegroundColor Cyan
    & $ArtworkScript
}
if (-not (Test-Path $SmallArtwork -PathType Leaf) -or -not (Test-Path $PanelArtwork -PathType Leaf)) {
    throw "Les visuels du wizard Inno Setup n'ont pas été générés."
}
if ($Rebuild -or -not (Test-Path $ExecutablePath -PathType Leaf)) {
    Write-Host "Aucun exécutable disponible : construction de Vision Lab..." -ForegroundColor Yellow
    & (Join-Path $Root "build_exe.ps1")
}
if (-not (Test-Path $ExecutablePath -PathType Leaf)) {
    throw "dist\VisionLab\VisionLab.exe est absent. Lancez build_exe.ps1."
}

# Recherche Inno Setup 6/7 sans supposer un emplacement unique.
$CompilerCommand = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
$CompilerPath = if ($CompilerCommand) { $CompilerCommand.Source } else { $null }
if (-not $CompilerPath) {
    $ProgramFilesX86 = [Environment]::GetFolderPath("ProgramFilesX86")
    $Candidates = @(
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 7\ISCC.exe"),
        (Join-Path $ProgramFilesX86 "Inno Setup 6\ISCC.exe"),
        (Join-Path $ProgramFilesX86 "Inno Setup 7\ISCC.exe")
    ) | Where-Object { $_ -and (Test-Path $_ -PathType Leaf) }
    if ($Candidates.Count -gt 0) { $CompilerPath = $Candidates[0] }
}
if (-not $CompilerPath) {
    throw "ISCC.exe introuvable. Installez Inno Setup 6 ou 7 (Windows x64), puis relancez."
}

$InstallerDirectory = Join-Path $Root "dist\installer"
New-Item -ItemType Directory -Force -Path $InstallerDirectory | Out-Null
$OutputPath = Join-Path $InstallerDirectory "VisionLab_Setup_v$Version.exe"
$ChecksumPath = "$OutputPath.sha256"
Remove-Item -Force $OutputPath, $ChecksumPath -ErrorAction SilentlyContinue

Write-Host "Compilation Inno Setup : version $Version" -ForegroundColor Cyan
& $CompilerPath "/Qp" "/DMyAppVersion=$Version" $IssPath
if ($LASTEXITCODE -ne 0) {
    throw "La compilation Inno Setup a échoué (code $LASTEXITCODE)."
}
if (-not (Test-Path $OutputPath -PathType Leaf)) {
    throw "Inno Setup n'a pas produit l'installateur attendu : $OutputPath."
}

$InstallerFile = Get-Item $OutputPath
if ($InstallerFile.Length -lt 10MB) {
    throw "L'installateur paraît anormalement petit ($($InstallerFile.Length) octets)."
}
$Hash = (Get-FileHash -Algorithm SHA256 -Path $OutputPath).Hash.ToLowerInvariant()
Set-Content -Path $ChecksumPath -Value "$Hash  $($InstallerFile.Name)" -Encoding ASCII

Write-Host ""
Write-Host "Installateur créé : $OutputPath" -ForegroundColor Green
Write-Host ("Taille : {0:N1} Mio" -f ($InstallerFile.Length / 1MB))
Write-Host "SHA-256 : $Hash"
Write-Host "Somme de contrôle : $ChecksumPath"
Write-Host ""
Write-Host "Important : l'installateur contient les modèles intégrés et ne requiert pas Internet pour l'installation." -ForegroundColor Green
Write-Host "La signature Authenticode, nécessaire pour afficher un éditeur vérifié, n'est pas incluse dans cette étape."
