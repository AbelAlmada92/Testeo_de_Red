# Genera dist\TestRed.exe, un ejecutable que funciona en PCs sin Python instalado.
#
# Uso (desde la carpeta del proyecto, en PowerShell):
#     .\compilar_exe.ps1
#
# Si PowerShell bloquea el script, ejecútelo así:
#     powershell -ExecutionPolicy Bypass -File .\compilar_exe.ps1

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "Instalando dependencias de compilación..." -ForegroundColor Cyan
python -m pip install -r requirements-dev.txt
if ($LASTEXITCODE -ne 0) { throw "No se pudieron instalar las dependencias." }

Write-Host "Ejecutando pruebas automáticas..." -ForegroundColor Cyan
python -m unittest discover -s tests -t .
if ($LASTEXITCODE -ne 0) { throw "Las pruebas fallaron: no se genera el ejecutable." }

Write-Host "Generando el ejecutable..." -ForegroundColor Cyan
python -m PyInstaller --onefile --console --clean --noconfirm --name TestRed TestRed.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller no pudo generar el ejecutable." }

Write-Host ""
Write-Host "Listo: dist\TestRed.exe" -ForegroundColor Green
Write-Host "Puede copiar junto al .exe un config.json para personalizarlo."
