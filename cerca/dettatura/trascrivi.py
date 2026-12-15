"""Processo dedicato alla singola dettatura, senza connessioni di rete."""

import subprocess
import sys

import imageio_ffmpeg
import numpy as np
from pywhispercpp.model import Model


def trascrivi(audio, modello):
    dati = subprocess.check_output([
        imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error", "-threads", "1",
        "-protocol_whitelist", "file", "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,ogg,wav,mp3,flac,aac",
        "-i", audio, "-map", "0:a:0", "-vn", "-t", "301", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1",
    ], timeout=30)
    campioni = np.frombuffer(dati, dtype="<i2")
    if len(campioni) > 300 * 16000:
        sys.exit(2)
    if not len(campioni) or np.max(np.abs(campioni.astype(np.int32))) < 100:
        return ""
    motore = Model(modello, n_threads=3, language="it", translate=False, print_progress=False,
                   print_realtime=False, print_timestamps=False, no_context=True)
    segmenti = motore.transcribe(campioni.astype(np.float32) / 32768.0)
    return " ".join(s.text.strip() for s in segmenti if s.text.strip())


if __name__ == "__main__":
    print(trascrivi(sys.argv[1], sys.argv[2]))
