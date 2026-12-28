#requires -Version 5.1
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
$ArtworkScript = Join-Path $Root "prepare_installer_assets.ps1"

if (-not (Test-Path $IssPath -PathType Leaf)) {
    throw "Fichier Inno Setup introuvable : VisionLab_Setup.iss."
}
if (-not (Test-Path $ArtworkScript -PathType Leaf)) {
    throw "Le générateur des visuels de l'installateur est absent : $ArtworkScript."
}

# Toujours régénérer les bitmaps : aucun visuel ne doit rester obsolète.
Write-Host "Génération des visuels haute définition de l'installateur..." -ForegroundColor Cyan
try {
    & $ArtworkScript
}
catch {
    throw "La génération des visuels de l'installateur a échoué : $($_.Exception.Message)"
}

$SmallArtwork = Join-Path $Root "assets\logos\installer-small.bmp"
$PanelArtwork = Join-Path $Root "assets\logos\installer-panel.bmp"
foreach ($Artwork in @($SmallArtwork, $PanelArtwork)) {
    if (-not (Test-Path $Artwork -PathType Leaf)) {
        throw "Visuel de l'installateur absent : $Artwork."
    }
    if ((Get-Item $Artwork).Length -lt 100KB) {
        throw "Visuel de l'installateur anormalement petit : $Artwork."
    }
}

$NeedsBuild = $Rebuild -or -not (Test-Path $ExecutablePath -PathType Leaf)

if ($NeedsBuild) {
    Write-Host "Construction de Vision Lab..." -ForegroundColor Yellow
    & (Join-Path $Root "build_exe.ps1")
    if ($LASTEXITCODE -ne 0) {
        throw "La construction de Vision Lab a échoué (code $LASTEXITCODE)."
    }
}

if (-not (Test-Path $ExecutablePath -PathType Leaf)) {
    throw "dist\VisionLab\VisionLab.exe est absent. Lancez build_exe.ps1."
}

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
Write-Host "L'installateur contient les modèles intégrés et ne requiert pas Internet pour l'installation." -ForegroundColor Green
Write-Host "La signature Authenticode n'est pas incluse dans cette étape."
