# ==============================================================================
# STREAMLAB - ARRANQUE DE DEMOSTRACIÓN EN VIVO (PRESENTACIÓN 3)
# Uso:
#   .\iniciar_demo.ps1            -> Levanta Docker + Interfaz Transaccional y Dashboard (:8080)
#   .\iniciar_demo.ps1 -Consola   -> (Alternativa) Abre el menú por consola demo_cli.py
# ==============================================================================
param(
    [switch]$Consola
)

$ErrorActionPreference = "Stop"

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host " STREAMLAB - Interfaz Transaccional & Dashboard Poliglota (Entrega 3)" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan

Write-Host "`n[1/2] Levantando contenedores en Docker Compose..." -ForegroundColor Yellow
docker compose up -d
docker compose ps

if ($Consola) {
    Write-Host "`n[2/2] Abriendo Consola Interactiva demo_cli.py..." -ForegroundColor Green
    python demo_cli.py
} else {
    Write-Host "`n[2/2] Iniciando Interfaz Transaccional y Dashboard en http://127.0.0.1:8080 ..." -ForegroundColor Green
    Start-Process "http://127.0.0.1:8080"
    python app_streamlab.py
}
