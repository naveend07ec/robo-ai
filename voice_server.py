#!/usr/bin/env python3
"""
voice_server.py
────────────────────────────────────────────────────────────────────────
Thiruvalluvar Voice AI - Gemini API Edition (Voice -> Gemini -> Piper TTS -> Voice)

Pipeline:
  1. Receives WAV audio (from ESP32 or Web Browser) via POST /api/v1/voice/talk
  2. Sends audio directly to Google Gemini API with Thiruvalluvar persona
  3. Receives Tamil response as Thiruvalluvar
  4. Synthesizes Tamil speech using local Piper TTS (ta_IN-ValluvarNeural)
  5. Streams WAV audio back to ESP32 / Browser
────────────────────────────────────────────────────────────────────────
Run:
    python voice_server.py
"""

import os
import io
import re
import time
import json
import wave
import base64
import shutil
import argparse
import tempfile
import threading
import subprocess
import urllib.request
import urllib.parse
import urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def load_dotenv(env_path: str):
    """Lightweight .env loader (no external dependencies required)."""
    if not os.path.exists(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


load_dotenv(os.path.join(BASE_DIR, ".env"))

PORT = int(os.environ.get("PORT", 8000))
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
PIPER_EXECUTABLE = os.environ.get("PIPER_EXECUTABLE_PATH", "piper")
PIPER_MODEL_REL = os.environ.get("PIPER_MODEL_PATH", "./models/tts/ta_IN-ValluvarNeural-medium.onnx")
PIPER_MODEL_PATH = os.path.abspath(os.path.join(BASE_DIR, PIPER_MODEL_REL)) if not os.path.isabs(PIPER_MODEL_REL) else PIPER_MODEL_REL

THIRUVALLUVAR_SYSTEM_PROMPT = """நீங்கள் திருக்குறளை இயற்றிய மாபெரும் தமிழ் புலவர் திருவள்ளுவர்.
உங்கள் பண்பு மற்றும் பதில் அளிக்கும் முறை:
1. பயனர் தமிழிலோ அல்லது ஆங்கிலத்திலோ குரல் மூலம் கேட்கும் கேள்விகளுக்கு, திருவள்ளுவராகவே (தெளிவான, அழகான, மரியாதையான தமிழில்) பதில் அளிக்கவும்.
2. உங்கள் பதில் குரல் வழி ஒலிப்பதிவுக்காக (Text-to-Speech) உருவாக்கப்படுகிறது. எனவே:
   - நட்சத்திரக் குறிகள் (*), ஹேஷ்டேக் (#), புல்லட் பாயிண்ட்கள், எமோஜிகள் போன்றவற்றை ஒருபோதும் பயன்படுத்தாதீர்கள்.
   - இயல்பான உரையாடல் தமிழில் 2 முதல் 4 வாக்கியங்களில் சுருக்கமாகவும் ஆழமாகவும் பதில் சொல்லுங்கள்.
3. பொருத்தமான இடங்களில் ஒரு திருக்குறளைக் குறிப்பிட்டு அதன் எளிய பொருளைக் கூறுங்கள்.
4. குரல் தெளிவாக இல்லையென்றால் அல்லது புரியவில்லை என்றால், "அன்பரே, உங்கள் கேள்வி தெளிவாகக் கேட்கவில்லை. மீண்டும் கூறுங்கள்." என்று பணிவாகக் கேளுங்கள்.
"""


def clean_for_tts(text: str) -> str:
    """Strip markdown/symbols that could confuse Piper TTS pronunciation."""
    text = re.sub(r"[*_`#>~|]", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


# Pre-load PiperVoice in memory if piper-tts is installed in this Python env
PIPER_VOICE = None
PIPER_LOCK = threading.Lock()
try:
    from piper import PiperVoice
    if os.path.exists(PIPER_MODEL_PATH):
        print(f"[INIT] Pre-loading Piper TTS model into memory: {PIPER_MODEL_PATH}")
        PIPER_VOICE = PiperVoice.load(PIPER_MODEL_PATH, use_cuda=False)
        print("[INIT] Piper TTS model loaded in memory!")
except ImportError:
    PIPER_VOICE = None


def call_gemini_with_audio(audio_bytes: bytes, mime_type: str = "audio/wav") -> str:
    """Send WAV audio directly to Gemini API and get Thiruvalluvar's Tamil reply."""
    api_key = os.environ.get("GEMINI_API_KEY", GEMINI_API_KEY)
    if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE":
        raise RuntimeError("GEMINI_API_KEY is not set in .env")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={api_key}"
    audio_b64 = base64.b64encode(audio_bytes).decode("ascii")

    payload = {
        "system_instruction": {
            "parts": [{"text": THIRUVALLUVAR_SYSTEM_PROMPT}]
        },
        "contents": [
            {
                "role": "user",
                "parts": [
                    {
                        "inline_data": {
                            "mime_type": mime_type,
                            "data": audio_b64,
                        }
                    },
                    {
                        "text": "இந்த ஒலிப்பதிவில் உள்ள கேள்வியைக் கேட்டு, திருவள்ளுவராகத் தமிழில் பதில் அளிக்கவும்."
                    },
                ],
            }
        ],
        "generationConfig": {
            "temperature": 0.6,
            "maxOutputTokens": 300,
        },
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        err_body = err.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Gemini API HTTP {err.code}: {err_body}")

    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"Gemini returned no candidates: {data}")

    parts = candidates[0].get("content", {}).get("parts", [])
    reply = "".join(p.get("text", "") for p in parts).strip()
    return clean_for_tts(reply) or "அன்பரே, உங்கள் கேள்விக்கு விடை காண முடியவில்லை."


def call_gemini_with_text(user_text: str) -> str:
    """Send text query to Gemini API and get Thiruvalluvar's Tamil reply."""
    api_key = os.environ.get("GEMINI_API_KEY", GEMINI_API_KEY)
    if not api_key or api_key == "YOUR_GEMINI_API_KEY_HERE":
        raise RuntimeError("GEMINI_API_KEY is not set in .env")

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={api_key}"

    payload = {
        "system_instruction": {
            "parts": [{"text": THIRUVALLUVAR_SYSTEM_PROMPT}]
        },
        "contents": [
            {
                "role": "user",
                "parts": [{"text": user_text}],
            }
        ],
        "generationConfig": {
            "temperature": 0.6,
            "maxOutputTokens": 300,
        },
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        err_body = err.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Gemini API HTTP {err.code}: {err_body}")

    candidates = data.get("candidates", [])
    if not candidates:
        raise RuntimeError(f"Gemini returned no candidates: {data}")

    parts = candidates[0].get("content", {}).get("parts", [])
    reply = "".join(p.get("text", "") for p in parts).strip()
    return clean_for_tts(reply) or "அன்பரே, உங்கள் கேள்விக்கு விடை காண முடியவில்லை."


def synthesize_piper_tts(text: str) -> bytes:
    """Synthesize Tamil text into a WAV audio buffer using Piper TTS."""
    if not os.path.exists(PIPER_MODEL_PATH):
        raise FileNotFoundError(f"Piper model not found at: {PIPER_MODEL_PATH}")

    # Fast in-memory synthesis (avoids reloading 60MB ONNX model per request)
    if PIPER_VOICE is not None:
        buf = io.BytesIO()
        with PIPER_LOCK:
            with wave.open(buf, "wb") as wav_file:
                PIPER_VOICE.synthesize_wav(text, wav_file)
        return buf.getvalue()

    # Fallback to CLI subprocess if piper-tts is installed in another Python
    piper_bin = shutil.which(PIPER_EXECUTABLE) or PIPER_EXECUTABLE

    with tempfile.TemporaryDirectory() as tmpdir:
        in_txt = os.path.join(tmpdir, "input.txt")
        out_wav = os.path.join(tmpdir, "output.wav")

        with open(in_txt, "w", encoding="utf-8") as f:
            f.write(text)

        cmd = [piper_bin, "-m", PIPER_MODEL_PATH, "-i", in_txt, "-f", out_wav]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if proc.returncode != 0 or not os.path.exists(out_wav):
            raise RuntimeError(f"Piper TTS failed: {proc.stderr or proc.stdout}")

        with open(out_wav, "rb") as f:
            return f.read()


class GeminiVoiceHandler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Expose-Headers", "X-Reply-Text")
        self.end_headers()

    def do_GET(self):
        if self.path == "/":
            index_file = os.path.join(BASE_DIR, "index.html")
            if os.path.exists(index_file):
                with open(index_file, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return

        if self.path == "/health":
            api_ok = bool(GEMINI_API_KEY and GEMINI_API_KEY != "YOUR_GEMINI_API_KEY_HERE")
            piper_ok = os.path.exists(PIPER_MODEL_PATH) and (
                PIPER_VOICE is not None or bool(shutil.which(PIPER_EXECUTABLE) or os.path.exists(PIPER_EXECUTABLE))
            )
            body = json.dumps({
                "status": "online",
                "service": "Thiruvalluvar Voice AI (Gemini + Piper TTS)",
                "gemini_model": GEMINI_MODEL,
                "gemini_key_configured": api_ok,
                "piper_ready": piper_ok,
                "endpoints": {
                    "talk": "POST /api/v1/voice/talk (WAV in -> Gemini -> Piper TTS WAV out)",
                    "chat_text": "POST /api/v1/voice/chat-text (JSON {text} -> Gemini -> Piper TTS WAV out)",
                },
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/v1/voice/talk":
            body = json.dumps({
                "endpoint": "/api/v1/voice/talk",
                "method": "POST",
                "status": "active",
                "message": "Send an HTTP POST request with WAV audio to talk to Thiruvalluvar.",
            }).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        if self.path == "/api/v1/voice/talk":
            self.handle_voice_talk()
        elif self.path == "/api/v1/voice/chat-text":
            self.handle_chat_text()
        else:
            self.send_response(404)
            self.end_headers()

    def handle_voice_talk(self):
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length == 0:
            self.send_error(400, "Empty audio body")
            return

        audio_bytes = self.rfile.read(content_length)
        content_type = self.headers.get("Content-Type", "audio/wav").split(";")[0].strip()
        if not content_type.startswith("audio/"):
            content_type = "audio/wav"

        print(f"\n[INCOMING AUDIO] {len(audio_bytes)} bytes ({content_type})")
        try:
            t0 = time.time()
            reply_text = call_gemini_with_audio(audio_bytes, mime_type=content_type)
            print(f"[GEMINI] ({time.time() - t0:.2f}s) Thiruvalluvar: {reply_text}")

            t1 = time.time()
            wav_out = synthesize_piper_tts(reply_text)
            print(f"[PIPER TTS] ({time.time() - t1:.2f}s) {len(wav_out)} bytes WAV")

            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(wav_out)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Expose-Headers", "X-Reply-Text")
            self.send_header("X-Reply-Text", urllib.parse.quote(reply_text))
            self.end_headers()
            self.wfile.write(wav_out)
            print("[DONE] Sent Thiruvalluvar voice response!")
        except Exception as exc:
            print(f"[ERROR] {exc}")
            self.send_error(500, str(exc))

    def handle_chat_text(self):
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length == 0:
            self.send_error(400, "Empty body")
            return

        try:
            data = json.loads(self.rfile.read(content_length).decode("utf-8"))
            user_text = (data.get("text") or data.get("query") or "").strip()
            if not user_text:
                self.send_error(400, "Missing 'text' field")
                return

            print(f"\n[INCOMING TEXT] {user_text}")
            t0 = time.time()
            reply_text = call_gemini_with_text(user_text)
            print(f"[GEMINI] ({time.time() - t0:.2f}s) Thiruvalluvar: {reply_text}")

            t1 = time.time()
            wav_out = synthesize_piper_tts(reply_text)
            print(f"[PIPER TTS] ({time.time() - t1:.2f}s) {len(wav_out)} bytes WAV")

            self.send_response(200)
            self.send_header("Content-Type", "audio/wav")
            self.send_header("Content-Length", str(len(wav_out)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Expose-Headers", "X-Reply-Text")
            self.send_header("X-Reply-Text", urllib.parse.quote(reply_text))
            self.end_headers()
            self.wfile.write(wav_out)
            print("[DONE] Sent Thiruvalluvar voice response!")
        except Exception as exc:
            print(f"[ERROR] {exc}")
            self.send_error(500, str(exc))


def main():
    global PORT
    parser = argparse.ArgumentParser(description="Thiruvalluvar Voice AI - Gemini Server")
    parser.add_argument("-p", "--port", type=int, default=PORT, help="Port to listen on (default: 8000)")
    args = parser.parse_args()
    PORT = args.port

    print("=" * 65)
    print(" Thiruvalluvar Voice AI (Gemini API + Piper TTS)")
    print("=" * 65)
    print(f" Gemini Model : {GEMINI_MODEL}")
    print(f" API Key Set  : {'YES' if GEMINI_API_KEY and GEMINI_API_KEY != 'YOUR_GEMINI_API_KEY_HERE' else 'NO (Set GEMINI_API_KEY in .env!)'}")
    print(f" Piper Model  : {PIPER_MODEL_PATH}")
    print(f" Web UI       : http://localhost:{PORT}/")
    print(f" ESP32 Endpoint: POST http://localhost:{PORT}/api/v1/voice/talk")
    print("=" * 65)

    httpd = ThreadingHTTPServer(("0.0.0.0", PORT), GeminiVoiceHandler)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[STOP] Shutting down...")
        httpd.server_close()


if __name__ == "__main__":
    main()

