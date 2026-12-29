#requires -Version 5.1
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Génère les visuels haute définition d'Inno Setup depuis le PNG maître.
# icon.ico est volontairement exclu : sa résolution maximale est de 256x256.
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogoPath = Join-Path $ProjectRoot 'assets\logos\icon.png'
$LogoDirectory = Split-Path -Parent $LogoPath
$SmallOutput = Join-Path $LogoDirectory 'installer-small.bmp'

if (-not (Test-Path -LiteralPath $LogoPath -PathType Leaf)) {
    throw "Logo PNG haute résolution introuvable : $LogoPath"
}

Add-Type -AssemblyName System.Drawing

function New-VisionLabArtwork {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][int]$Width,
        [Parameter(Mandatory = $true)][int]$Height,
        [Parameter(Mandatory = $true)][string]$OutputPath,
        [Parameter(Mandatory = $true)][System.Drawing.Image]$SourceLogo
    )

    $bitmap = $null
    $graphics = $null
    $background = $null
    $titleFont = $null
    $subtitleFont = $null
    $titleBrush = $null
    $subtitleBrush = $null
    $lineBrush = $null
    $format = $null
    $temporaryPath = "$OutputPath.tmp"

    try {
        $bitmap = [System.Drawing.Bitmap]::new(
            $Width, $Height, [System.Drawing.Imaging.PixelFormat]::Format24bppRgb
        )
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
        $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $graphics.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $graphics.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
        $graphics.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit

        $bounds = [System.Drawing.Rectangle]::new(0, 0, $Width, $Height)
        $top = [System.Drawing.Color]::FromArgb(255, 18, 36, 59)
        $bottom = [System.Drawing.Color]::FromArgb(255, 11, 20, 34)
        $background = [System.Drawing.Drawing2D.LinearGradientBrush]::new($bounds, $top, $bottom, 90.0)
        $graphics.FillRectangle($background, $bounds)

        $logoSize = [int]($Width * 0.56)
        $logoRect = [System.Drawing.Rectangle]::new(
            [int](($Width - $logoSize) / 2),
            [int](($Height - $logoSize) / 2),
            $logoSize,
            $logoSize
        )
        $graphics.DrawImage($SourceLogo, $logoRect)

        $bitmap.Save($temporaryPath, [System.Drawing.Imaging.ImageFormat]::Bmp)
        Move-Item -LiteralPath $temporaryPath -Destination $OutputPath -Force
    }
    catch {
        if (Test-Path -LiteralPath $temporaryPath) {
            Remove-Item -LiteralPath $temporaryPath -Force -ErrorAction SilentlyContinue
        }
        throw
    }
    finally {
        if ($format) { $format.Dispose() }
        if ($lineBrush) { $lineBrush.Dispose() }
        if ($subtitleBrush) { $subtitleBrush.Dispose() }
        if ($titleBrush) { $titleBrush.Dispose() }
        if ($subtitleFont) { $subtitleFont.Dispose() }
        if ($titleFont) { $titleFont.Dispose() }
        if ($background) { $background.Dispose() }
        if ($graphics) { $graphics.Dispose() }
        if ($bitmap) { $bitmap.Dispose() }
    }
}

$sourceLogo = $null
try {
    $sourceLogo = [System.Drawing.Image]::FromFile($LogoPath)
    if ($sourceLogo.Width -lt 512 -or $sourceLogo.Height -lt 512) {
        throw "Le PNG maître doit mesurer au moins 512x512 pixels. Dimensions : $($sourceLogo.Width)x$($sourceLogo.Height)."
    }

    # Image carrée haute résolution pour l'en-tête de l'assistant Inno Setup.
    New-VisionLabArtwork -Width 768 -Height 768 -OutputPath $SmallOutput -SourceLogo $sourceLogo

    foreach ($output in @($SmallOutput)) {
        $file = Get-Item -LiteralPath $output
        if ($file.Length -lt 100KB) {
            throw "Le visuel généré paraît incomplet : $($file.FullName)"
        }
    }

    Write-Host ''
    Write-Host 'Logo haute définition généré depuis assets\logos\icon.png :' -ForegroundColor Green
    Write-Host "  En-tête : $SmallOutput (768 x 768)"
    Write-Host ''
}
finally {
    if ($sourceLogo) { $sourceLogo.Dispose() }
}
