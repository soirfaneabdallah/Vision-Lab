[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "Continue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$ModelDataName = "dinov2_backbone.onnx.data"
$ModelDataUrl = "https://github.com/soirfaneabdallah/Vision-Lab/releases/download/v1.0.0/dinov2_backbone.onnx.data"
$ModelDataSize = 88342528L
$ModelDataSha256 = "be262910b67687076ec54b9d21c08d4dd3a96a62478eeecc6c68082ce07611cc"

function Invoke-Native {
    param(
        [Parameter(Mandatory = $true)][string]$Executable,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [Parameter(Mandatory = $true)][string]$FailureMessage
    )
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "$FailureMessage (code de sortie : $LASTEXITCODE)."
    }
}

function Test-Python312 {
    param([string]$Executable, [string[]]$PrefixArguments)
    & $Executable @PrefixArguments -c "import struct,sys; assert sys.version_info[:2] == (3,12), sys.version; assert struct.calcsize('P') == 8, 'Python 64 bits requis'"
    return ($LASTEXITCODE -eq 0)
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  VISION LAB - CONSTRUCTION DE L'APPLICATION WINDOWS" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

if ($env:OS -ne "Windows_NT") {
    throw "Ce script doit être exécuté sous Windows 64 bits."
}
if (-not (Test-Path ".\VisionLab.spec")) {
    throw "VisionLab.spec introuvable. Lancez le script depuis le dépôt Vision Lab."
}
if (-not (Test-Path ".\assets\logos\icon.ico")) {
    throw "Icône absente : assets\logos\icon.ico."
}

$running = Get-Process -Name "VisionLab" -ErrorAction SilentlyContinue
if ($running) {
    throw "Fermez Vision Lab avant de reconstruire dist/ et build/."
}

# Choix explicite de Python 3.12 x64, la même version que la CI Windows.
$BasePython = $null
$BasePythonPrefix = @()
$PyLauncher = Get-Command "py.exe" -ErrorAction SilentlyContinue
if ($PyLauncher -and (Test-Python312 -Executable $PyLauncher.Source -PrefixArguments @("-3.12"))) {
    $BasePython = $PyLauncher.Source
    $BasePythonPrefix = @("-3.12")
}
if (-not $BasePython) {
    $PythonCommand = Get-Command "python.exe" -ErrorAction SilentlyContinue
    if ($PythonCommand -and (Test-Python312 -Executable $PythonCommand.Source -PrefixArguments @())) {
        $BasePython = $PythonCommand.Source
    }
}
if (-not $BasePython) {
    throw "Python 3.12 64 bits est requis. Installez Python 3.12 x64 puis relancez."
}

# Vérifie la présence et l'intégrité du sidecar DINOv2 avant le packaging.
$ModelsDirectory = Join-Path $Root "models"
New-Item -ItemType Directory -Force -Path $ModelsDirectory | Out-Null
$ModelDataPath = Join-Path $ModelsDirectory $ModelDataName
$NeedsDownload = $true
if (Test-Path $ModelDataPath) {
    $Existing = Get-Item $ModelDataPath
    $ExistingHash = (Get-FileHash -Algorithm SHA256 -Path $ModelDataPath).Hash.ToLowerInvariant()
    if ($Existing.Length -eq $ModelDataSize -and $ExistingHash -eq $ModelDataSha256) {
        $NeedsDownload = $false
        Write-Host "Poids DINOv2 déjà présents et vérifiés." -ForegroundColor Green
    } else {
        Write-Warning "Le fichier DINOv2 local est incomplet ou invalide : nouveau téléchargement."
        Remove-Item -Force $ModelDataPath
    }
}
if ($NeedsDownload) {
    $TemporaryPath = "$ModelDataPath.download"
    Remove-Item -Force $TemporaryPath -ErrorAction SilentlyContinue
    try {
        Write-Host "Téléchargement des poids DINOv2 (environ 84 Mio)..." -ForegroundColor Yellow
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri $ModelDataUrl -OutFile $TemporaryPath -UseBasicParsing
        $Downloaded = Get-Item $TemporaryPath
        $DownloadedHash = (Get-FileHash -Algorithm SHA256 -Path $TemporaryPath).Hash.ToLowerInvariant()
        if ($Downloaded.Length -ne $ModelDataSize) {
            throw "Taille incorrecte : $($Downloaded.Length) octets, $ModelDataSize attendus."
        }
        if ($DownloadedHash -ne $ModelDataSha256) {
            throw "SHA-256 incorrect pour $ModelDataName."
        }
        Move-Item -Force $TemporaryPath $ModelDataPath
        Write-Host "Poids DINOv2 téléchargés et vérifiés." -ForegroundColor Green
    } catch {
        Remove-Item -Force $TemporaryPath -ErrorAction SilentlyContinue
        throw "Impossible de préparer le modèle DINOv2 : $($_.Exception.Message)"
    }
}

# Télécharge cloudflared depuis la release officielle et vérifie son empreinte.
$CloudflaredVersion = "2026.12.1"
$CloudflaredName = "cloudflared-windows-amd64.exe"
$CloudflaredUrl = "https://github.com/cloudflare/cloudflared/releases/download/$CloudflaredVersion/$CloudflaredName"
$CloudflaredSha256 = "a2d069c637a199e208a83fc38247ae7cccd128d90d2335ed74f31224cb83db3b"
$ToolsDirectory = Join-Path $Root "tools"
New-Item -ItemType Directory -Force -Path $ToolsDirectory | Out-Null
$CloudflaredPath = Join-Path $ToolsDirectory "cloudflared.exe"
$CloudflaredNeedsDownload = $true
if (Test-Path $CloudflaredPath) {
    $CurrentHash = (Get-FileHash -Algorithm SHA256 -Path $CloudflaredPath).Hash.ToLowerInvariant()
    if ($CurrentHash -eq $CloudflaredSha256) {
        $CloudflaredNeedsDownload = $false
        Write-Host "cloudflared déjà présent et vérifié." -ForegroundColor Green
    } else {
        Remove-Item -Force $CloudflaredPath
    }
}
if ($CloudflaredNeedsDownload) {
    $CloudflaredTemp = "$CloudflaredPath.download"
    Remove-Item -Force $CloudflaredTemp -ErrorAction SilentlyContinue
    try {
        Write-Host "Téléchargement de cloudflared $CloudflaredVersion..." -ForegroundColor Yellow
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Invoke-WebRequest -Uri $CloudflaredUrl -OutFile $CloudflaredTemp -UseBasicParsing
        $ActualHash = (Get-FileHash -Algorithm SHA256 -Path $CloudflaredTemp).Hash.ToLowerInvariant()
        if ($ActualHash -ne $CloudflaredSha256) { throw "SHA-256 incorrect pour cloudflared.exe." }
        Move-Item -Force $CloudflaredTemp $CloudflaredPath
        Write-Host "cloudflared téléchargé et vérifié." -ForegroundColor Green
    } catch {
        Remove-Item -Force $CloudflaredTemp -ErrorAction SilentlyContinue
        throw "Impossible de préparer cloudflared : $($_.Exception.Message)"
    }
}

# Vérification de tous les fichiers requis avant de lancer PyInstaller.
$RequiredModelFiles = @(
    "dinov2_backbone.onnx",
    "dinov2_backbone.onnx.data",
    "classifier_fish.onnx",
    "classifier_fish.names",
    "classifier_waste_direct.onnx",
    "classifier_waste_direct.json",
    "model_det_fish.pkl",
    "registry.json"
)
$Missing = @($RequiredModelFiles | Where-Object { -not (Test-Path (Join-Path $ModelsDirectory $_) -PathType Leaf) })
if ($Missing.Count -gt 0) {
    throw "Modèles requis absents : $($Missing -join ', ')."
}

# Un environnement dédié empêche les dépendances de recherche/entraînement
# installées sur le poste de contaminer l'édition d'inférence distribuée.
$VenvDirectory = Join-Path $Root ".venv-build"
$VenvPython = Join-Path $VenvDirectory "Scripts\python.exe"
$RecreateVenv = $Force -or -not (Test-Path $VenvPython)
if (-not $RecreateVenv) {
    & $VenvPython -c "import struct,sys; assert sys.version_info[:2] == (3,12); assert struct.calcsize('P') == 8, 'Python 64 bits requis'"
    if ($LASTEXITCODE -ne 0) { $RecreateVenv = $true }
}
if ($RecreateVenv -and (Test-Path $VenvDirectory)) {
    Remove-Item -Recurse -Force $VenvDirectory
}
if (-not (Test-Path $VenvPython)) {
    Invoke-Native -Executable $BasePython -Arguments ($BasePythonPrefix + @("-m", "venv", $VenvDirectory)) -FailureMessage "Création de l'environnement virtuel échouée"
}
if (-not (Test-Path $VenvPython)) {
    throw "L'environnement virtuel n'a pas créé Scripts\python.exe."
}

Write-Host "Installation des dépendances de construction..." -ForegroundColor Cyan
Invoke-Native -Executable $VenvPython -Arguments @("-m", "pip", "install", "--upgrade", "pip") -FailureMessage "Mise à jour de pip échouée"
Invoke-Native -Executable $VenvPython -Arguments @("-m", "pip", "install", "-r", "requirements-build.txt") -FailureMessage "Installation des dépendances échouée"

$ImportProbe = @'
import importlib
modules = [
    "PySide6", "PySide6.QtCore", "PySide6.QtWidgets",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork", "PySide6.QtSvg",
    "cv2", "numpy", "onnxruntime", "supervision", "trackers",
    "sklearn", "scipy", "joblib", "pandas", "matplotlib", "PIL",
    "matplotlib.backends.backend_qtagg",
    "matplotlib.backends.backend_qt5agg",
    "imagehash", "fpdf", "aiohttp", "cryptography",
    "qrcode", "requests", "psutil",
]
missing = []
for name in modules:
    try:
        importlib.import_module(name)
    except Exception as exc:
        missing.append(f'{name}: {exc}')
if missing:
    raise SystemExit("Dépendances runtime indisponibles:\n" + "\n".join(missing))
print("Import runtime : OK")
'@
# Transmet le script de contrôle dans un fichier UTF-8 temporaire.
# Cela évite les pertes de guillemets lors du passage d'un bloc Python multilignes
# comme argument natif à python.exe depuis Windows PowerShell.
$ImportProbePath = Join-Path $env:TEMP ("VisionLab-import-probe-" + [Guid]::NewGuid().ToString("N") + ".py")
try {
    [System.IO.File]::WriteAllText(
        $ImportProbePath,
        $ImportProbe,
        (New-Object System.Text.UTF8Encoding($false))
    )
    Invoke-Native -Executable $VenvPython -Arguments @($ImportProbePath) -FailureMessage "Le contrôle des imports runtime a échoué"
} finally {
    Remove-Item -Force $ImportProbePath -ErrorAction SilentlyContinue
}

if (-not $SkipTests) {
    Write-Host "Exécution des tests automatisés..." -ForegroundColor Cyan
    Invoke-Native -Executable $VenvPython -Arguments @("-m", "compileall", "-q", "main.py", "fishid", "tests", "tools", "scripts") -FailureMessage "Compilation syntaxique échouée"
    Invoke-Native -Executable $VenvPython -Arguments @("-m", "py_compile", "VisionLab.spec") -FailureMessage "La syntaxe VisionLab.spec est invalide"
    Invoke-Native -Executable $VenvPython -Arguments @("-m", "unittest", "discover", "-s", "tests", "-v") -FailureMessage "La suite de tests a échoué"
}

# Nettoyage contrôlé : ne touche ni aux modèles sources ni aux données utilisateur.
foreach ($Directory in @((Join-Path $Root "build"), (Join-Path $Root "dist"))) {
    if (Test-Path $Directory) {
        Remove-Item -Recurse -Force $Directory
    }
}
Write-Host "Construction PyInstaller..." -ForegroundColor Cyan
Invoke-Native -Executable $VenvPython -Arguments @("-m", "PyInstaller", "--clean", "--noconfirm", "VisionLab.spec") -FailureMessage "PyInstaller a échoué"

$AppDirectory = Join-Path $Root "dist\VisionLab"
$ExecutablePath = Join-Path $AppDirectory "VisionLab.exe"
if (-not (Test-Path $ExecutablePath -PathType Leaf)) {
    throw "PyInstaller n'a pas produit dist\VisionLab\VisionLab.exe."
}
foreach ($Filename in $RequiredModelFiles) {
    $PackagedPath = Join-Path (Join-Path $AppDirectory "models") $Filename
    if (-not (Test-Path $PackagedPath -PathType Leaf)) {
        throw "Ressource absente de l'application packagée : models\$Filename."
    }
}
$PackagedCloudflared = Join-Path $AppDirectory "tools\cloudflared.exe"
if (-not (Test-Path $PackagedCloudflared -PathType Leaf)) {
    throw "cloudflared.exe est absent de l'application packagée."
}
$PackagedCloudflaredHash = (Get-FileHash -Algorithm SHA256 -Path $PackagedCloudflared).Hash.ToLowerInvariant()
if ($PackagedCloudflaredHash -ne $CloudflaredSha256) {
    throw "Le cloudflared.exe packagé n'a pas le SHA-256 attendu."
}

$PackagedDataHash = (Get-FileHash -Algorithm SHA256 -Path (Join-Path $AppDirectory "models\$ModelDataName")).Hash.ToLowerInvariant()
if ($PackagedDataHash -ne $ModelDataSha256) {
    throw "Le fichier DINOv2 présent dans dist n'a pas le SHA-256 attendu."
}

# Contrôle strict du contenu livré : seuls les huit fichiers de modèles de
# référence sont autorisés. Les versions installées, checkpoints, modèles
# personnels et métadonnées utilisateur restent dans le profil local.
$PackagedModelDirectory = Join-Path $AppDirectory "models"
$UnexpectedModelEntries = @(
    Get-ChildItem -LiteralPath $PackagedModelDirectory -Force |
        Where-Object { $_.PSIsContainer -or $_.Name -notin $RequiredModelFiles }
)
if ($UnexpectedModelEntries.Count -gt 0) {
    $Names = ($UnexpectedModelEntries | ForEach-Object { $_.Name }) -join ", "
    throw "Contenu non autorisé dans le dossier models du paquet : $Names."
}

# Les répertoires de travail ne doivent jamais être présents à la racine
# de l'application distribuée.
$ForbiddenRuntimeDirectories = @(
    "output", "history", "projects", "experiments",
    "annotations", "logs", "sessions"
)
foreach ($DirectoryName in $ForbiddenRuntimeDirectories) {
    $Candidate = Join-Path $AppDirectory $DirectoryName
    if (Test-Path $Candidate) {
        throw "Données de travail détectées dans le paquet : $DirectoryName."
    }
}

# Les fichiers d'historique ne sont pas des ressources de l'application.
$ForbiddenRuntimeFiles = @(
    "session_history.json",
    "events.jsonl",
    "experiments.json",
    "annotations.json",
    "active_model_versions.json"
)
$BundledHistoryFiles = @(
    Get-ChildItem -LiteralPath $AppDirectory -Recurse -File |
        Where-Object { $_.Name -in $ForbiddenRuntimeFiles }
)
if ($BundledHistoryFiles.Count -gt 0) {
    $Names = ($BundledHistoryFiles | ForEach-Object { $_.FullName }) -join ", "
    throw "Fichiers d'historique détectés dans le paquet : $Names."
}

# Le smoke test lance l'exécutable PyInstaller et exécute réellement les deux
# pipelines ONNX sur une image synthétique, sans caméra ni interface graphique.
$VerificationPath = Join-Path $env:TEMP "VisionLab-build-verification.txt"
$SmokeId = [Guid]::NewGuid().ToString("N")
$SmokeModelsDirectory = Join-Path $env:TEMP "VisionLab-build-user-models-$SmokeId"
$SmokeProfileDirectory = Join-Path $env:TEMP "VisionLab-build-profile-$SmokeId"
$OriginalVerificationPath = $env:VISIONLAB_VERIFICATION_PATH
$OriginalUserModelsDirectory = $env:VISIONLAB_USER_MODELS_DIR
$OriginalLocalAppData = $env:LOCALAPPDATA
New-Item -ItemType Directory -Force -Path $SmokeModelsDirectory, $SmokeProfileDirectory | Out-Null
Remove-Item -Force $VerificationPath -ErrorAction SilentlyContinue
$env:VISIONLAB_VERIFICATION_PATH = $VerificationPath
$env:VISIONLAB_USER_MODELS_DIR = $SmokeModelsDirectory
$env:LOCALAPPDATA = $SmokeProfileDirectory
try {
    Write-Host "Test de chargement et inférence ONNX dans l'exécutable..." -ForegroundColor Cyan
    $Process = Start-Process -FilePath $ExecutablePath -ArgumentList @("--verifier") -WorkingDirectory $AppDirectory -PassThru
    if (-not $Process.WaitForExit(300000)) {
        $Process.Kill()
        throw "Le smoke test de l'exécutable dépasse cinq minutes."
    }
    $Process.Refresh()
    if ($Process.ExitCode -ne 0) {
        $Details = if (Test-Path $VerificationPath) { Get-Content $VerificationPath -Raw } else { "Aucun rapport produit." }
        throw "Le smoke test a échoué (code $($Process.ExitCode)). $Details"
    }
    if (-not (Test-Path $VerificationPath -PathType Leaf)) {
        throw "L'exécutable n'a pas produit son rapport de vérification."
    }
    $Report = Get-Content $VerificationPath -Raw
    if ($Report -notmatch "Fish inference: OK" -or $Report -notmatch "Waste inference: OK") {
        throw "Le rapport ne confirme pas les inférences des deux pipelines. $Report"
    }
    Write-Host "Smoke test de l'exécutable : OK" -ForegroundColor Green
} finally {
    if ($null -eq $OriginalVerificationPath) {
        Remove-Item Env:\VISIONLAB_VERIFICATION_PATH -ErrorAction SilentlyContinue
    } else {
        $env:VISIONLAB_VERIFICATION_PATH = $OriginalVerificationPath
    }
    if ($null -eq $OriginalUserModelsDirectory) {
        Remove-Item Env:\VISIONLAB_USER_MODELS_DIR -ErrorAction SilentlyContinue
    } else {
        $env:VISIONLAB_USER_MODELS_DIR = $OriginalUserModelsDirectory
    }
    if ($null -eq $OriginalLocalAppData) {
        Remove-Item Env:\LOCALAPPDATA -ErrorAction SilentlyContinue
    } else {
        $env:LOCALAPPDATA = $OriginalLocalAppData
    }
    Remove-Item -Recurse -Force $SmokeModelsDirectory, $SmokeProfileDirectory -ErrorAction SilentlyContinue
    Remove-Item -Force $VerificationPath -ErrorAction SilentlyContinue
}

$SizeBytes = (Get-ChildItem $AppDirectory -Recurse -File | Measure-Object -Property Length -Sum).Sum
Write-Host ""
Write-Host "Application prête : $ExecutablePath" -ForegroundColor Green
Write-Host ("Taille du dossier packagé : {0:N1} Mio" -f ($SizeBytes / 1MB))
Write-Host "Étape suivante : .\build_installer.ps1"
