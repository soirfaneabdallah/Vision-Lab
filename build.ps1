[CmdletBinding()]
param(
    [ValidatePattern('^\d+\.\d+\.\d+$')]
    [string]$Version = "1.0.1",
    [switch]$SkipTests,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

Write-Host "VISION LAB - CHAINE COMPLETE DE LIVRAISON WINDOWS" -ForegroundColor Cyan

$BuildArguments = @()
if ($SkipTests) { $BuildArguments += "-SkipTests" }
if ($Force) { $BuildArguments += "-Force" }
& (Join-Path $Root "build_exe.ps1") @BuildArguments
if ($LASTEXITCODE -ne 0) {
    throw "La génération de l'exécutable a échoué."
}

& (Join-Path $Root "build_installer.ps1") -Version $Version
if ($LASTEXITCODE -ne 0) {
    throw "La génération de l'installateur a échoué."
}

Write-Host ""
Write-Host "LIVRAISON TERMINEE" -ForegroundColor Green
Write-Host "Application : dist\VisionLab\VisionLab.exe"
Write-Host "Installateur : dist\installer\VisionLab_Setup_v$Version.exe"
