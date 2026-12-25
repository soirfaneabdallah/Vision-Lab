# Construit Vision Lab dans un environnement neuf. Lancer depuis la racine du projet.
$ErrorActionPreference = "Stop"
python -m venv .venv-build
$py = ".\.venv-build\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements-build.txt
if ($LASTEXITCODE) { throw "Installation des dépendances échouée" }
& $py -m PyInstaller --clean --noconfirm VisionLab.spec
if ($LASTEXITCODE) { throw "Construction échouée" }
Write-Host "Prêt : dist\VisionLab\VisionLab.exe (compiler ensuite VisionLab_Setup.iss)"
