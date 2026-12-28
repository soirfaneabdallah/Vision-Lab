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
$PanelOutput = Join-Path $LogoDirectory 'installer-panel.bmp'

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
        [Parameter(Mandatory = $true)][System.Drawing.Image]$SourceLogo,
        [Parameter(Mandatory = $true)][ValidateSet('Header', 'Panel')][string]$Layout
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

        if ($Layout -eq 'Header') {
            $logoSize = [int]($Width * 0.56)
            $logoRect = [System.Drawing.Rectangle]::new(
                [int](($Width - $logoSize) / 2),
                [int](($Height - $logoSize) / 2),
                $logoSize,
                $logoSize
            )
            $graphics.DrawImage($SourceLogo, $logoRect)
        }
        else {
            $logoSize = [int]($Width * 0.43)
            $logoRect = [System.Drawing.Rectangle]::new(
                [int](($Width - $logoSize) / 2),
                [int]($Height * 0.20),
                $logoSize,
                $logoSize
            )
            $graphics.DrawImage($SourceLogo, $logoRect)

            $titleFont = [System.Drawing.Font]::new(
                'Segoe UI', [single]($Width * 0.052),
                [System.Drawing.FontStyle]::Semibold,
                [System.Drawing.GraphicsUnit]::Pixel
            )
            $subtitleFont = [System.Drawing.Font]::new(
                'Segoe UI', [single]($Width * 0.021),
                [System.Drawing.FontStyle]::Regular,
                [System.Drawing.GraphicsUnit]::Pixel
            )
            $titleBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(255, 244, 247, 251))
            $subtitleBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(230, 174, 192, 214))
            $lineBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(90, 112, 145, 180))
            $format = [System.Drawing.StringFormat]::new()
            $format.Alignment = [System.Drawing.StringAlignment]::Center
            $format.LineAlignment = [System.Drawing.StringAlignment]::Center

            $titleY = [single]($Height * 0.66)
            $titleHeight = [single]($Height * 0.075)
            $subtitleY = [single]($Height * 0.735)
            $subtitleHeight = [single]($Height * 0.05)
            $titleRect = [System.Drawing.RectangleF]::new(12, $titleY, $Width - 24, $titleHeight)
            $subtitleRect = [System.Drawing.RectangleF]::new(12, $subtitleY, $Width - 24, $subtitleHeight)
            $graphics.DrawString('VISION LAB', $titleFont, $titleBrush, $titleRect, $format)
            $graphics.DrawString('COMPUTER VISION', $subtitleFont, $subtitleBrush, $subtitleRect, $format)

            $lineY = [single]($Height * 0.82)
            $graphics.FillRectangle(
                $lineBrush,
                [single]($Width * 0.30),
                $lineY,
                [single]($Width * 0.40),
                [single]([Math]::Max(2, $Width * 0.003))
            )
        }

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

    # Trois fois les dimensions de composition usuelles pour les écrans HiDPI.
    New-VisionLabArtwork -Width 768 -Height 768 -OutputPath $SmallOutput -SourceLogo $sourceLogo -Layout 'Header'
    New-VisionLabArtwork -Width 720 -Height 1377 -OutputPath $PanelOutput -SourceLogo $sourceLogo -Layout 'Panel'

    foreach ($output in @($SmallOutput, $PanelOutput)) {
        $file = Get-Item -LiteralPath $output
        if ($file.Length -lt 100KB) {
            throw "Le visuel généré paraît incomplet : $($file.FullName)"
        }
    }

    Write-Host ''
    Write-Host 'Visuels haute définition générés depuis assets\logos\icon.png :' -ForegroundColor Green
    Write-Host "  En-tête : $SmallOutput (768 x 768)"
    Write-Host "  Panneau : $PanelOutput (720 x 1377)"
    Write-Host ''
}
finally {
    if ($sourceLogo) { $sourceLogo.Dispose() }
}
