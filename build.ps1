# RevPCB en Windows sin «make».   Uso:  powershell -ExecutionPolicy Bypass -File build.ps1 [tarea]
#   venv   crea .venv e instala las dependencias
#   run    abre RevPCB desde el código fuente
#   test   corre las pruebas
#   build  compila dist\RevPCB.exe   (tarea por defecto)
#   dist   build + dist\RevPCB-<versión>-windows.zip
#   clean  borra build\ y dist\
param([string]$Task = "build")
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$py = ".venv\Scripts\python.exe"
$version = (Select-String -Path revpcb\__init__.py -Pattern '"(.+)"').Matches[0].Groups[1].Value

function Install-Venv([string]$req) {
    if (-not (Test-Path $py)) {
        $base = (Get-Command py -ErrorAction SilentlyContinue)
        if ($base) { & py -3 -m venv .venv } else { & python -m venv .venv }
        if ($LASTEXITCODE) { throw "No se pudo crear el entorno: instalá Python 3.10 o más nuevo desde python.org" }
        & $py -m pip install --upgrade pip
    }
    & $py -m pip install -r $req
    if ($LASTEXITCODE) { throw "Falló la instalación de dependencias" }
}

switch ($Task) {
    "venv"  { Install-Venv requirements.txt }
    "run"   { Install-Venv requirements.txt; & $py rev_pcb.py }
    "test"  { Install-Venv requirements.txt; & $py tools\run_tests.py build\test-output; exit $LASTEXITCODE }
    "build" {
        Install-Venv requirements-dev.txt
        & $py -m PyInstaller --noconfirm --clean RevPCB.spec
        if ($LASTEXITCODE) { throw "Falló PyInstaller" }
        Write-Host "Listo: dist\RevPCB.exe"
    }
    "dist"  {
        & $PSCommandPath build
        Compress-Archive -Force -Path dist\RevPCB.exe -DestinationPath "dist\RevPCB-$version-windows.zip"
        Write-Host "Listo: dist\RevPCB-$version-windows.zip"
    }
    "clean" { Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue }
    default { Get-Content $PSCommandPath -TotalCount 8 | Select-Object -Skip 1 }
}
