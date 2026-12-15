"""Voce italiana locale. Riceve testo da stdin e produce un WAV."""

import io
import sys
import wave

import onnxruntime
from piper_tts import PiperVoice

if __name__ == "__main__":
    onnxruntime.disable_telemetry_events()
    voce = PiperVoice.load(sys.argv[1])
    audio = io.BytesIO()
    with wave.open(audio, "wb") as file:
        voce.synthesize_wav(sys.stdin.read(), file)
    sys.stdout.buffer.write(audio.getvalue())
