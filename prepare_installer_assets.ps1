#requires -Version 5.1
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Génère les bitmaps personnalisés d'Inno Setup à partir du véritable logo
# assets\logos\icon.ico. L'API Win32 est utilisée pour dessiner l'ICO : elle
# évite l'exception System.Drawing.Icon.ToBitmap() rencontrée avec certains
# fichiers ICO contenant plusieurs images ou des frames PNG.
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogoPath = Join-Path $ProjectRoot 'assets\logos\icon.ico'
$LogoDirectory = Split-Path -Parent $LogoPath
$SmallOutput = Join-Path $LogoDirectory 'installer-small.bmp'
$PanelOutput = Join-Path $LogoDirectory 'installer-panel.bmp'

if (-not (Test-Path -LiteralPath $LogoPath -PathType Leaf)) {
    throw "Logo introuvable : $LogoPath"
}

$logoInfo = Get-Item -LiteralPath $LogoPath
if ($logoInfo.Length -lt 22) {
    throw "Le fichier ICO est trop petit ou invalide : $LogoPath"
}

# Vérification minimale de l'en-tête ICO et des limites de ses ressources.
[byte[]]$icoBytes = [System.IO.File]::ReadAllBytes($LogoPath)
$reserved = [BitConverter]::ToUInt16($icoBytes, 0)
$resourceType = [BitConverter]::ToUInt16($icoBytes, 2)
$resourceCount = [BitConverter]::ToUInt16($icoBytes, 4)

if ($reserved -ne 0 -or $resourceType -ne 1 -or $resourceCount -lt 1) {
    throw "Le fichier n'a pas un en-tête ICO valide : $LogoPath"
}

$validResourceFound = $false
for ($i = 0; $i -lt $resourceCount; $i++) {
    $entryOffset = 6 + (16 * $i)
    if (($entryOffset + 16) -gt $icoBytes.Length) {
        break
    }

    $resourceSize = [BitConverter]::ToUInt32($icoBytes, $entryOffset + 8)
    $imageOffset = [BitConverter]::ToUInt32($icoBytes, $entryOffset + 12)
    $resourceEnd = [uint64]$imageOffset + [uint64]$resourceSize

    if ($resourceSize -gt 0 -and $imageOffset -ge 6 -and $resourceEnd -le [uint64]$icoBytes.Length) {
        $validResourceFound = $true
        break
    }
}

if (-not $validResourceFound) {
    throw "Aucune image valide n'a été trouvée dans le fichier ICO : $LogoPath"
}

Add-Type -AssemblyName System.Drawing

# Déclarations natives Windows. LoadImage charge le fichier ICO avec le
# décodeur Windows et DrawIconEx le compose directement dans le bitmap cible.
if (-not ('VisionLab.NativeIcon' -as [type])) {
    $nativeSource = @'
using System;
using System.Runtime.InteropServices;

namespace VisionLab
{
    public static class NativeIcon
    {
        public const uint IMAGE_ICON = 1;
        public const uint LR_LOADFROMFILE = 0x0010;
        public const uint DI_NORMAL = 0x0003;

        [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        public static extern IntPtr LoadImage(
            IntPtr hInst,
            string name,
            uint type,
            int cx,
            int cy,
            uint fuLoad);

        [DllImport("user32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        public static extern bool DrawIconEx(
            IntPtr hdc,
            int x,
            int y,
            IntPtr hIcon,
            int cx,
            int cy,
            uint istepIfAniCur,
            IntPtr hbrFlickerFreeDraw,
            uint diFlags);

        [DllImport("user32.dll", SetLastError = true)]
        [return: MarshalAs(UnmanagedType.Bool)]
        public static extern bool DestroyIcon(IntPtr hIcon);
    }
}
'@
    Add-Type -TypeDefinition $nativeSource -Language CSharp
}

function Draw-VisionLabIcon {
    param(
        [Parameter(Mandatory = $true)]
        [System.Drawing.Graphics]$Graphics,

        [Parameter(Mandatory = $true)]
        [IntPtr]$IconHandle,

        [Parameter(Mandatory = $true)]
        [System.Drawing.Rectangle]$Destination
    )

    $hdc = [IntPtr]::Zero
    try {
        $hdc = $Graphics.GetHdc()
        $drawn = [VisionLab.NativeIcon]::DrawIconEx(
            $hdc,
            $Destination.X,
            $Destination.Y,
            $IconHandle,
            $Destination.Width,
            $Destination.Height,
            0,
            [IntPtr]::Zero,
            [VisionLab.NativeIcon]::DI_NORMAL
        )

        if (-not $drawn) {
            $win32Error = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
            $detail = [System.ComponentModel.Win32Exception]::new($win32Error).Message
            throw "Windows n'a pas pu dessiner le logo (erreur $win32Error) : $detail"
        }
    }
    finally {
        if ($hdc -ne [IntPtr]::Zero) {
            $Graphics.ReleaseHdc($hdc)
        }
    }
}

function New-VisionLabBitmap {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][ValidateRange(1, 4096)][int]$Width,
        [Parameter(Mandatory = $true)][ValidateRange(1, 4096)][int]$Height,
        [Parameter(Mandatory = $true)][string]$OutputPath,
        [Parameter(Mandatory = $true)][IntPtr]$ApplicationIconHandle,
        [Parameter(Mandatory = $true)][bool]$IsPanel
    )

    $bitmap = $null
    $graphics = $null
    $iconTileBrush = $null
    $accentBrush = $null
    $backgroundBrush = $null
    $titleBrush = $null
    $subtitleBrush = $null
    $titleFont = $null
    $subtitleFont = $null
    $stringFormat = $null
    $temporaryPath = "$OutputPath.tmp"

    try {
        $bitmap = [System.Drawing.Bitmap]::new(
            $Width,
            $Height,
            [System.Drawing.Imaging.PixelFormat]::Format24bppRgb
        )
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
        $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $graphics.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $graphics.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit

        $bounds = [System.Drawing.Rectangle]::new(0, 0, $Width, $Height)
        $topColor = [System.Drawing.Color]::FromArgb(255, 9, 17, 31)
        $bottomColor = [System.Drawing.Color]::FromArgb(255, 17, 42, 64)
        $backgroundBrush = [System.Drawing.Drawing2D.LinearGradientBrush]::new(
            $bounds,
            $topColor,
            $bottomColor,
            35.0
        )
        $graphics.FillRectangle($backgroundBrush, $bounds)

        # Motifs décoratifs très légers, dans la palette de Vision Lab.
        $accentBrush = [System.Drawing.SolidBrush]::new(
            [System.Drawing.Color]::FromArgb(24, 83, 170, 220)
        )
        if ($IsPanel) {
            $graphics.FillEllipse($accentBrush, -95, 15, 250, 250)
            $graphics.FillEllipse($accentBrush, 120, 305, 210, 210)
        }
        else {
            $graphics.FillEllipse($accentBrush, -35, -45, 180, 180)
        }

        if ($IsPanel) {
            $tileSize = 126
            $tileX = [int](($Width - $tileSize) / 2)
            $tileY = 92
            $iconTileBrush = [System.Drawing.SolidBrush]::new(
                [System.Drawing.Color]::FromArgb(38, 255, 255, 255)
            )
            $graphics.FillEllipse($iconTileBrush, $tileX, $tileY, $tileSize, $tileSize)

            $logoSize = 96
            $logoRect = [System.Drawing.Rectangle]::new(
                [int](($Width - $logoSize) / 2),
                ($tileY + [int](($tileSize - $logoSize) / 2)),
                $logoSize,
                $logoSize
            )
            Draw-VisionLabIcon -Graphics $graphics -IconHandle $ApplicationIconHandle -Destination $logoRect

            $titleBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::White)
            $subtitleBrush = [System.Drawing.SolidBrush]::new(
                [System.Drawing.Color]::FromArgb(220, 191, 211, 231)
            )
            $titleFont = [System.Drawing.Font]::new(
                'Segoe UI', 18, [System.Drawing.FontStyle]::Bold,
                [System.Drawing.GraphicsUnit]::Pixel
            )
            $subtitleFont = [System.Drawing.Font]::new(
                'Segoe UI', 9, [System.Drawing.FontStyle]::Regular,
                [System.Drawing.GraphicsUnit]::Pixel
            )
            $stringFormat = [System.Drawing.StringFormat]::new()
            $stringFormat.Alignment = [System.Drawing.StringAlignment]::Center
            $stringFormat.LineAlignment = [System.Drawing.StringAlignment]::Center

            $titleRect = [System.Drawing.RectangleF]::new(12.0, 242.0, [single]($Width - 24), 34.0)
            $subtitleRect = [System.Drawing.RectangleF]::new(12.0, 280.0, [single]($Width - 24), 25.0)
            $graphics.DrawString('VISION LAB', $titleFont, $titleBrush, $titleRect, $stringFormat)
            $graphics.DrawString('COMPUTER VISION', $subtitleFont, $subtitleBrush, $subtitleRect, $stringFormat)
        }
        else {
            $tileSize = 166
            $tileX = [int](($Width - $tileSize) / 2)
            $tileY = [int](($Height - $tileSize) / 2)
            $iconTileBrush = [System.Drawing.SolidBrush]::new(
                [System.Drawing.Color]::FromArgb(38, 255, 255, 255)
            )
            $graphics.FillEllipse($iconTileBrush, $tileX, $tileY, $tileSize, $tileSize)

            $logoSize = 132
            $logoRect = [System.Drawing.Rectangle]::new(
                [int](($Width - $logoSize) / 2),
                [int](($Height - $logoSize) / 2),
                $logoSize,
                $logoSize
            )
            Draw-VisionLabIcon -Graphics $graphics -IconHandle $ApplicationIconHandle -Destination $logoRect
        }

        # Écriture temporaire, puis remplacement atomique du bitmap précédent.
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
        if ($stringFormat) { $stringFormat.Dispose() }
        if ($subtitleFont) { $subtitleFont.Dispose() }
        if ($titleFont) { $titleFont.Dispose() }
        if ($subtitleBrush) { $subtitleBrush.Dispose() }
        if ($titleBrush) { $titleBrush.Dispose() }
        if ($iconTileBrush) { $iconTileBrush.Dispose() }
        if ($accentBrush) { $accentBrush.Dispose() }
        if ($backgroundBrush) { $backgroundBrush.Dispose() }
        if ($graphics) { $graphics.Dispose() }
        if ($bitmap) { $bitmap.Dispose() }
    }
}

$applicationIconHandle = [IntPtr]::Zero
try {
    # Le chargement et le rendu sont confiés à Windows, pas à Icon.ToBitmap().
    # La taille 256x256 demande la meilleure résolution disponible dans l'ICO.
    $applicationIconHandle = [VisionLab.NativeIcon]::LoadImage(
        [IntPtr]::Zero,
        $LogoPath,
        [VisionLab.NativeIcon]::IMAGE_ICON,
        256,
        256,
        [VisionLab.NativeIcon]::LR_LOADFROMFILE
    )

    if ($applicationIconHandle -eq [IntPtr]::Zero) {
        $win32Error = [Runtime.InteropServices.Marshal]::GetLastWin32Error()
        $detail = [System.ComponentModel.Win32Exception]::new($win32Error).Message
        throw "Impossible de charger le logo ICO (erreur Windows $win32Error) : $detail`nFichier : $LogoPath"
    }

    New-VisionLabBitmap -Width 256 -Height 256 `
        -OutputPath $SmallOutput -ApplicationIconHandle $applicationIconHandle -IsPanel $false

    New-VisionLabBitmap -Width 240 -Height 459 `
        -OutputPath $PanelOutput -ApplicationIconHandle $applicationIconHandle -IsPanel $true

    Write-Host ''
    Write-Host 'Ressources graphiques Vision Lab générées avec succès :' -ForegroundColor Green
    Write-Host "  Logo carré : $SmallOutput"
    Write-Host "  Panneau    : $PanelOutput"
    Write-Host ''
    Write-Host 'Vous pouvez maintenant compiler VisionLab_Setup.iss avec Inno Setup 6.6+ ou 7.' -ForegroundColor Cyan
}
finally {
    if ($applicationIconHandle -ne [IntPtr]::Zero) {
        [void][VisionLab.NativeIcon]::DestroyIcon($applicationIconHandle)
    }
}
