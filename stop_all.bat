@echo off
title Stop Thiruvalluvar Gemini Voice AI
color 0C

echo Stopping Voice Gateway on Port 8000...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8000 ^| findstr LISTENING 2^>nul') do (
    taskkill /f /pid %%a >nul 2>&1
)

echo Stopping Cloudflare Tunnel...
taskkill /f /im cloudflared.exe >nul 2>&1

echo Done!
timeout /t 2 >nul

