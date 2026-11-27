# ==============================================================================
# STREAMLAB - ARRANQUE ULTRALIVIANO POR CONSOLA (RECOMENDADO PARA DEMO EN VIVO)
# Uso:
#   .\iniciar_demo.ps1         -> Abre el menú interactivo en consola (0 riesgo de RAM)
#   .\iniciar_demo.ps1 -Web    -> (Opcional) Levanta la interfaz web en el puerto 8080
# ==============================================================================
param(
    [switch]$Web
)

$ErrorActionPreference = "Stop"

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host " STREAMLAB - Arquitectura Poliglota (PostgreSQL 16 + MongoDB 7.0)" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan

Write-Host "`n[1/2] Levantando contenedores en Docker Compose..." -ForegroundColor Yellow
docker compose up -d
docker compose ps

if ($Web) {
    Write-Host "`n[2/2] Iniciando interfaz Web opcional en http://127.0.0.1:8080 ..." -ForegroundColor Green
    Start-Process "http://127.0.0.1:8080"
    python app_streamlab.py
} else {
    Write-Host "`n[2/2] Abriendo Consola Interactiva de Demostracion en Vivo..." -ForegroundColor Green
    python demo_cli.py
}
