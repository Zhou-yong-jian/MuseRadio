from __future__ import annotations

import math
from pathlib import Path

CLAP_SAMPLE_RATE = 48_000


def load_audio_mono(path: str | Path, sample_rate: int = CLAP_SAMPLE_RATE):
    """Load audio as mono float32 and resample without librosa's JIT cold start."""

    try:
        import numpy as np
        import soundfile as sf
        from scipy.signal import resample_poly
    except ImportError as error:
        raise RuntimeError("Install MuseRadio with the 'clap' extra") from error

    audio, source_rate = sf.read(Path(path), dtype="float32", always_2d=True)
    mono = audio.mean(axis=1, dtype=np.float32)
    if source_rate != sample_rate:
        divisor = math.gcd(source_rate, sample_rate)
        mono = resample_poly(mono, sample_rate // divisor, source_rate // divisor).astype(
            np.float32, copy=False
        )
    return mono

