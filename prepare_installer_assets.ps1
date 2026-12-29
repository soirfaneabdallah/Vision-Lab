#requires -Version 5.1
[CmdletBinding()]
param(
    [string]$Version = '1.0.1'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Référence splash_screen.py : #121D31, #22314D, #3B82F6, #F4F8FF,
# #5F7394, emblème prioritaire et typographie Segoe UI.
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogoDirectory = Join-Path $ProjectRoot 'assets\logos'
$EmblemPath = Join-Path $LogoDirectory 'emblem.png'
$FallbackLogoPath = Join-Path $LogoDirectory 'icon.png'
$SmallOutput = Join-Path $LogoDirectory 'installer-small.bmp'
$PanelOutput = Join-Path $LogoDirectory 'installer-panel.bmp'

if (Test-Path -LiteralPath $EmblemPath -PathType Leaf) {
    $LogoPath = $EmblemPath
} elseif (Test-Path -LiteralPath $FallbackLogoPath -PathType Leaf) {
    $LogoPath = $FallbackLogoPath
} else {
    throw "Aucun emblème PNG trouvé dans $LogoDirectory."
}

Add-Type -AssemblyName System.Drawing

function New-ContainedLogo {
    param(
        [Parameter(Mandatory = $true)][System.Drawing.Graphics]$Graphics,
        [Parameter(Mandatory = $true)][System.Drawing.Image]$Logo,
        [Parameter(Mandatory = $true)][System.Drawing.Rectangle]$Bounds,
        [double]$Scale = 0.66
    )
    $ratio = [Math]::Min($Bounds.Width / [double]$Logo.Width, $Bounds.Height / [double]$Logo.Height) * $Scale
    $width = [Math]::Max(1, [int][Math]::Round($Logo.Width * $ratio))
    $height = [Math]::Max(1, [int][Math]::Round($Logo.Height * $ratio))
    $x = $Bounds.X + [int](($Bounds.Width - $width) / 2)
    $y = $Bounds.Y + [int](($Bounds.Height - $height) / 2)
    $Graphics.DrawImage($Logo, [System.Drawing.Rectangle]::new($x, $y, $width, $height))
}

function New-InstallerSmallImage {
    param(
        [Parameter(Mandatory = $true)][System.Drawing.Image]$Logo,
        [Parameter(Mandatory = $true)][string]$OutputPath
    )
    $size = 768
    $bitmap = $null
    $graphics = $null
    $temporaryPath = "$OutputPath.tmp"
    try {
        $bitmap = [System.Drawing.Bitmap]::new($size, $size, [System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        $graphics.Clear([System.Drawing.Color]::FromArgb(255, 18, 29, 49))
        $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
        $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $graphics.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $graphics.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
        New-ContainedLogo -Graphics $graphics -Logo $Logo -Bounds ([System.Drawing.Rectangle]::new(40, 40, 688, 688)) -Scale 0.72
        $bitmap.Save($temporaryPath, [System.Drawing.Imaging.ImageFormat]::Bmp)
        Move-Item -LiteralPath $temporaryPath -Destination $OutputPath -Force
    } catch {
        if (Test-Path -LiteralPath $temporaryPath) { Remove-Item -LiteralPath $temporaryPath -Force -ErrorAction SilentlyContinue }
        throw
    } finally {
        if ($graphics) { $graphics.Dispose() }
        if ($bitmap) { $bitmap.Dispose() }
    }
}

function New-InstallerBrandPanel {
    param(
        [Parameter(Mandatory = $true)][System.Drawing.Image]$Logo,
        [Parameter(Mandatory = $true)][string]$OutputPath
    )
    # Rapport 164:314 attendu par Inno Setup, rendu en 3x pour le HiDPI.
    $width = 492
    $height = 942
    $bitmap = $null
    $graphics = $null
    $titleFont = $null
    $versionFont = $null
    $titleBrush = $null
    $versionBrush = $null
    $separatorBrush = $null
    $accentBrush = $null
    $format = $null
    $temporaryPath = "$OutputPath.tmp"
    try {
        $bitmap = [System.Drawing.Bitmap]::new($width, $height, [System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
        $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $graphics.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $graphics.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
        $graphics.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $graphics.Clear([System.Drawing.Color]::FromArgb(255, 18, 29, 49))

        $separatorBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(255, 34, 49, 77))
        $graphics.FillRectangle($separatorBrush, 486, 0, 6, $height)

        # Même emblème que celui privilégié par SplashScreen.
        New-ContainedLogo -Graphics $graphics -Logo $Logo -Bounds ([System.Drawing.Rectangle]::new(54, 105, 384, 330)) -Scale 0.90

        $format = [System.Drawing.StringFormat]::new()
        $format.Alignment = [System.Drawing.StringAlignment]::Center
        $format.LineAlignment = [System.Drawing.StringAlignment]::Center

        $titleFont = [System.Drawing.Font]::new('Segoe UI', 76, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
        $titleBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(255, 244, 248, 255))
        $graphics.DrawString('Vision Lab', $titleFont, $titleBrush, [System.Drawing.RectangleF]::new(18, 475, 456, 105), $format)

        $accentBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(255, 59, 130, 246))
        $graphics.FillRectangle($accentBrush, 207, 730, 78, 6)

        $versionFont = [System.Drawing.Font]::new('Segoe UI', 34, [System.Drawing.FontStyle]::Regular, [System.Drawing.GraphicsUnit]::Pixel)
        $versionBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(255, 95, 115, 148))
        $graphics.DrawString("Version $Version", $versionFont, $versionBrush, [System.Drawing.RectangleF]::new(18, 815, 456, 54), $format)

        $bitmap.Save($temporaryPath, [System.Drawing.Imaging.ImageFormat]::Bmp)
        Move-Item -LiteralPath $temporaryPath -Destination $OutputPath -Force
    } catch {
        if (Test-Path -LiteralPath $temporaryPath) { Remove-Item -LiteralPath $temporaryPath -Force -ErrorAction SilentlyContinue }
        throw
    } finally {
        if ($format) { $format.Dispose() }
        if ($separatorBrush) { $separatorBrush.Dispose() }
        if ($accentBrush) { $accentBrush.Dispose() }
        if ($versionBrush) { $versionBrush.Dispose() }
        if ($titleBrush) { $titleBrush.Dispose() }
        if ($versionFont) { $versionFont.Dispose() }
        if ($titleFont) { $titleFont.Dispose() }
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
    New-InstallerSmallImage -Logo $sourceLogo -OutputPath $SmallOutput
    New-InstallerBrandPanel -Logo $sourceLogo -OutputPath $PanelOutput

    $expected = @(
        @{ Path = $SmallOutput; Width = 768; Height = 768 },
        @{ Path = $PanelOutput; Width = 492; Height = 942 }
    )
    foreach ($item in $expected) {
        if (-not (Test-Path -LiteralPath $item.Path -PathType Leaf)) { throw "Visuel absent : $($item.Path)" }
        $check = [System.Drawing.Image]::FromFile($item.Path)
        try {
            if ($check.Width -ne $item.Width -or $check.Height -ne $item.Height) {
                throw "Dimensions incorrectes pour $($item.Path) : $($check.Width)x$($check.Height)."
            }
        } finally { $check.Dispose() }
        if ((Get-Item -LiteralPath $item.Path).Length -lt 100KB) { throw "Le visuel généré paraît incomplet : $($item.Path)" }
    }

    Write-Host ''
    Write-Host "Visuels de l'installateur générés depuis $([IO.Path]::GetFileName($LogoPath)) :" -ForegroundColor Green
    Write-Host "  Logo : $SmallOutput (768 x 768)"
    Write-Host "  Panneau : $PanelOutput (492 x 942, ratio 164:314)"
    Write-Host ''
} finally {
    if ($sourceLogo) { $sourceLogo.Dispose() }
}
)]
    [string]$Version = '1.0.1'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# Les visuels reprennent le splash_screen.py : couleurs, emblème et Segoe UI.
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogoDirectory = Join-Path $ProjectRoot 'assets\logos'
$EmblemPath = Join-Path $LogoDirectory 'emblem.png'
$FallbackLogoPath = Join-Path $LogoDirectory 'icon.png'
$SmallOutput = Join-Path $LogoDirectory 'installer-small.bmp'
$PanelOutput = Join-Path $LogoDirectory 'installer-panel.bmp'

if (Test-Path -LiteralPath $EmblemPath -PathType Leaf) {
    $LogoPath = $EmblemPath
} elseif (Test-Path -LiteralPath $FallbackLogoPath -PathType Leaf) {
    $LogoPath = $FallbackLogoPath
} else {
    throw "Aucun emblème PNG trouvé dans $LogoDirectory."
}

Add-Type -AssemblyName System.Drawing

function New-ContainedLogo {
    param(
        [Parameter(Mandatory = $true)][System.Drawing.Graphics]$Graphics,
        [Parameter(Mandatory = $true)][System.Drawing.Image]$Logo,
        [Parameter(Mandatory = $true)][System.Drawing.Rectangle]$Bounds,
        [double]$Scale = 0.66
    )
    $ratio = [Math]::Min($Bounds.Width / [double]$Logo.Width, $Bounds.Height / [double]$Logo.Height) * $Scale
    $width = [Math]::Max(1, [int][Math]::Round($Logo.Width * $ratio))
    $height = [Math]::Max(1, [int][Math]::Round($Logo.Height * $ratio))
    $x = $Bounds.X + [int](($Bounds.Width - $width) / 2)
    $y = $Bounds.Y + [int](($Bounds.Height - $height) / 2)
    $Graphics.DrawImage($Logo, [System.Drawing.Rectangle]::new($x, $y, $width, $height))
}

function New-InstallerSmallImage {
    param(
        [Parameter(Mandatory = $true)][System.Drawing.Image]$Logo,
        [Parameter(Mandatory = $true)][string]$OutputPath
    )
    $size = 768
    $bitmap = $null
    $graphics = $null
    $temporaryPath = "$OutputPath.tmp"
    try {
        $bitmap = [System.Drawing.Bitmap]::new($size, $size, [System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        $graphics.Clear([System.Drawing.Color]::FromArgb(255, 18, 29, 49))
        $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
        $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $graphics.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $graphics.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
        New-ContainedLogo -Graphics $graphics -Logo $Logo -Bounds ([System.Drawing.Rectangle]::new(40, 40, 688, 688)) -Scale 0.72
        $bitmap.Save($temporaryPath, [System.Drawing.Imaging.ImageFormat]::Bmp)
        Move-Item -LiteralPath $temporaryPath -Destination $OutputPath -Force
    } catch {
        if (Test-Path -LiteralPath $temporaryPath) { Remove-Item -LiteralPath $temporaryPath -Force -ErrorAction SilentlyContinue }
        throw
    } finally {
        if ($graphics) { $graphics.Dispose() }
        if ($bitmap) { $bitmap.Dispose() }
    }
}

function New-InstallerBrandPanel {
    param(
        [Parameter(Mandatory = $true)][System.Drawing.Image]$Logo,
        [Parameter(Mandatory = $true)][string]$OutputPath
    )
    # Rapport 164:314 attendu par Inno Setup, rendu en 3x pour le HiDPI.
    $width = 492
    $height = 942
    $bitmap = $null
    $graphics = $null
    $titleFont = $null
    $versionFont = $null
    $titleBrush = $null
    $versionBrush = $null
    $separatorBrush = $null
    $accentBrush = $null
    $format = $null
    $temporaryPath = "$OutputPath.tmp"
    try {
        $bitmap = [System.Drawing.Bitmap]::new($width, $height, [System.Drawing.Imaging.PixelFormat]::Format24bppRgb)
        $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
        $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::HighQuality
        $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $graphics.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $graphics.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
        $graphics.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::AntiAliasGridFit
        $graphics.Clear([System.Drawing.Color]::FromArgb(255, 18, 29, 49))

        $separatorBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(255, 34, 49, 77))
        $graphics.FillRectangle($separatorBrush, 486, 0, 6, $height)

        # Même emblème que celui privilégié par SplashScreen.
        New-ContainedLogo -Graphics $graphics -Logo $Logo -Bounds ([System.Drawing.Rectangle]::new(54, 105, 384, 330)) -Scale 0.76

        $format = [System.Drawing.StringFormat]::new()
        $format.Alignment = [System.Drawing.StringAlignment]::Center
        $format.LineAlignment = [System.Drawing.StringAlignment]::Center

        $titleFont = [System.Drawing.Font]::new('Segoe UI', 76, [System.Drawing.FontStyle]::Bold, [System.Drawing.GraphicsUnit]::Pixel)
        $titleBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(255, 244, 248, 255))
        $graphics.DrawString('Vision Lab', $titleFont, $titleBrush, [System.Drawing.RectangleF]::new(18, 475, 456, 105), $format)

        $accentBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(255, 59, 130, 246))
        $graphics.FillRectangle($accentBrush, 207, 730, 78, 6)

        $versionFont = [System.Drawing.Font]::new('Segoe UI', 34, [System.Drawing.FontStyle]::Regular, [System.Drawing.GraphicsUnit]::Pixel)
        $versionBrush = [System.Drawing.SolidBrush]::new([System.Drawing.Color]::FromArgb(255, 95, 115, 148))
        $graphics.DrawString('Vision Lab', $versionFont, $versionBrush, [System.Drawing.RectangleF]::new(18, 815, 456, 54), $format)

        $bitmap.Save($temporaryPath, [System.Drawing.Imaging.ImageFormat]::Bmp)
        Move-Item -LiteralPath $temporaryPath -Destination $OutputPath -Force
    } catch {
        if (Test-Path -LiteralPath $temporaryPath) { Remove-Item -LiteralPath $temporaryPath -Force -ErrorAction SilentlyContinue }
        throw
    } finally {
        if ($format) { $format.Dispose() }
        if ($separatorBrush) { $separatorBrush.Dispose() }
        if ($accentBrush) { $accentBrush.Dispose() }
        if ($versionBrush) { $versionBrush.Dispose() }
        if ($titleBrush) { $titleBrush.Dispose() }
        if ($versionFont) { $versionFont.Dispose() }
        if ($titleFont) { $titleFont.Dispose() }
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
    New-InstallerSmallImage -Logo $sourceLogo -OutputPath $SmallOutput
    New-InstallerBrandPanel -Logo $sourceLogo -OutputPath $PanelOutput

    $expected = @(
        @{ Path = $SmallOutput; Width = 768; Height = 768 },
        @{ Path = $PanelOutput; Width = 492; Height = 942 }
    )
    foreach ($item in $expected) {
        if (-not (Test-Path -LiteralPath $item.Path -PathType Leaf)) { throw "Visuel absent : $($item.Path)" }
        $check = [System.Drawing.Image]::FromFile($item.Path)
        try {
            if ($check.Width -ne $item.Width -or $check.Height -ne $item.Height) {
                throw "Dimensions incorrectes pour $($item.Path) : $($check.Width)x$($check.Height)."
            }
        } finally { $check.Dispose() }
        if ((Get-Item -LiteralPath $item.Path).Length -lt 100KB) { throw "Le visuel généré paraît incomplet : $($item.Path)" }
    }

    Write-Host ''
    Write-Host "Visuels de l'installateur générés depuis $([IO.Path]::GetFileName($LogoPath)) :" -ForegroundColor Green
    Write-Host "  Logo : $SmallOutput (768 x 768)"
    Write-Host "  Panneau : $PanelOutput (492 x 942, ratio 164:314)"
    Write-Host ''
} finally {
    if ($sourceLogo) { $sourceLogo.Dispose() }
}
