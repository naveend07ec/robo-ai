@echo off
title Thiruvalluvar Gemini Voice AI Launcher
color 0B

echo ============================================================
echo   Thiruvalluvar Voice AI - Gemini + Piper TTS Edition
echo ============================================================
echo.

set "ROOT_DIR=%~dp0"

echo [1/3] Starting Gemini Voice Gateway on port 8000...
start "Thiruvalluvar Gemini Server [Port 8000]" cmd /k "cd /d "%ROOT_DIR%" && python voice_server.py"

echo [2/3] Starting Cloudflare Tunnel for ESP32...
start "Thiruvalluvar Cloudflare Tunnel [Port 8000]" cmd /k "cloudflared tunnel --url http://localhost:8000"

echo [3/3] Opening Web UI in browser...
timeout /t 3 /nobreak >nul
start "" "http://localhost:8000/"

echo.
echo ============================================================
echo   Running!
echo ============================================================
echo   * Web Voice UI:     http://localhost:8000/
echo   * ESP32 Endpoint:   Copy the https://xxx.trycloudflare.com link
echo                       from the Cloudflare window + /api/v1/voice/talk
echo.
pause

