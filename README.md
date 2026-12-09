# Thiruvalluvar Voice AI — Gemini Edition (Voice → Gemini API → Piper TTS)

A lightweight, standalone **Voice-to-API-to-Voice** folder using **Google Gemini API** (with Thiruvalluvar persona) and **Piper TTS** (`ta_IN-ValluvarNeural-medium.onnx`).

No MongoDB, no NestJS, and no 500MB STT model required — Gemini natively listens to the incoming Tamil/English audio and responds as Thiruvalluvar, which Piper speaks out in Thiruvalluvar's voice.

---

## Folder Contents
* `voice_server.py` — Unified server (Port `8000`) handling ESP32 audio (`POST /api/v1/voice/talk`), text chat (`POST /api/v1/voice/chat-text`), and Web UI (`GET /`).
* `models/tts/` — Standalone copy of `ta_IN-ValluvarNeural-medium.onnx` and `.onnx.json`.
* `esp32/thiruvalluvar_esp32_client.ino` — ESP32 Arduino sketch ready to connect.
* `index.html` — Browser UI with microphone recording and text chat.
* `start_all.bat` / `stop_all.bat` — One-click launcher (Server + Cloudflare Tunnel + Web UI).

---

## Quick Start

1. Open `.env` and set your Gemini API key:
   ```env
   GEMINI_API_KEY=AIzaSy...
   ```
2. Double-click `start_all.bat` (or run `python voice_server.py`).
3. Open `http://localhost:8000/` in your browser to test with your mic, or point your ESP32 to `<cloudflare-url>/api/v1/voice/talk`.

