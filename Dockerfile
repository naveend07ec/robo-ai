FROM python:3.11-slim

WORKDIR /app

# Install piper-tts for Tamil speech synthesis
RUN pip install --no-cache-dir piper-tts

# Copy application files and Piper TTS model
COPY voice_server.py index.html ./
COPY models/ ./models/

ENV PORT=8000
ENV PYTHONUNBUFFERED=1
ENV OMP_NUM_THREADS=1
ENV PIPER_EXECUTABLE_PATH=piper
ENV PIPER_MODEL_PATH=./models/tts/ta_IN-ValluvarNeural-medium.onnx

EXPOSE 8000

CMD ["python", "voice_server.py"]
