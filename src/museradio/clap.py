from __future__ import annotations

from .domain import Track, Vector
from .vector import EmbeddingEncoder, normalize


class TransformersClapEncoder(EmbeddingEncoder):
    """CLAP audio/text encoder backed by Hugging Face Transformers.

    Model weights are loaded lazily when this class is instantiated. Audio and text
    embeddings produced by one instance always share the same semantic space.
    """

    def __init__(self, model_name: str = "laion/clap-htsat-unfused") -> None:
        try:
            import torch
            from transformers import ClapModel, ClapProcessor
        except ImportError as error:
            raise RuntimeError("Install MuseRadio with the 'clap' extra") from error

        self._torch = torch
        self._processor = ClapProcessor.from_pretrained(model_name)
        self._model = ClapModel.from_pretrained(model_name).eval()
        self._device = "cuda" if torch.cuda.is_available() else "cpu"
        self._model.to(self._device)
        self._model_name = model_name

    @property
    def space_id(self) -> str:
        return f"clap:{self._model_name}"

    def _on_device(self, inputs: dict[str, object]) -> dict[str, object]:
        return {key: value.to(self._device) for key, value in inputs.items()}

    def encode_text(self, text: str) -> Vector:
        inputs = self._processor(text=[text], return_tensors="pt", padding=True)
        with self._torch.inference_mode():
            embedding = self._model.get_text_features(**self._on_device(inputs))[0]
        return normalize(embedding.cpu().tolist())

    def encode_track(self, track: Track) -> Vector:
        if not track.audio_path:
            raise ValueError(f"track {track.track_id!r} has no audio_path")
        try:
            import librosa
        except ImportError as error:
            raise RuntimeError("Install MuseRadio with the 'clap' extra") from error
        audio, _ = librosa.load(track.audio_path, sr=48_000, mono=True)
        inputs = self._processor(audios=audio, sampling_rate=48_000, return_tensors="pt")
        with self._torch.inference_mode():
            embedding = self._model.get_audio_features(**self._on_device(inputs))[0]
        return normalize(embedding.cpu().tolist())
