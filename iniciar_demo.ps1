# ==============================================================================
# STREAMLAB - ARRANQUE RÁPIDO DE DEMOSTRACIÓN EN VIVO (Windows PowerShell)
# ==============================================================================
$ErrorActionPreference = "Stop"

Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host " STREAMLAB - Iniciando Arquitectura Poliglota (PostgreSQL + MongoDB)" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan

Write-Host "`n[1/3] Levantando contenedores en Docker Compose..." -ForegroundColor Yellow
docker compose up -d

Write-Host "`n[2/3] Verificando estado de los contenedores..." -ForegroundColor Yellow
docker compose ps

Write-Host "`n[3/3] Iniciando aplicacion interactiva en http://127.0.0.1:8080 ..." -ForegroundColor Green
Start-Process "http://127.0.0.1:8080"
python app_streamlab.py
