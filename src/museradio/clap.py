from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from .audio import CLAP_SAMPLE_RATE, load_audio_mono
from .domain import Track, Vector
from .vector import EmbeddingEncoder, normalize


class TransformersClapEncoder(EmbeddingEncoder):
    """CLAP audio/text encoder backed by Hugging Face Transformers.

    Model weights are loaded lazily when this class is instantiated. Audio and text
    embeddings produced by one instance always share the same semantic space.
    """

    def __init__(
        self,
        model_name: str = "laion/clap-htsat-unfused",
        device: str = "auto",
        local_files_only: bool = False,
    ) -> None:
        try:
            import torch
            from transformers import ClapModel, ClapProcessor
        except ImportError as error:
            raise RuntimeError("Install MuseRadio with the 'clap' extra") from error

        self._torch = torch
        self._processor = ClapProcessor.from_pretrained(
            model_name, local_files_only=local_files_only
        )
        self._model = ClapModel.from_pretrained(model_name, local_files_only=local_files_only).eval()
        if device not in {"auto", "cpu", "cuda"}:
            raise ValueError("device must be one of: auto, cpu, cuda")
        self._device = "cuda" if device == "auto" and torch.cuda.is_available() else device
        if self._device == "auto":
            self._device = "cpu"
        if self._device == "cuda" and not torch.cuda.is_available():
            raise RuntimeError("CUDA was requested but is not available")
        self._model.to(self._device)
        self._model_name = model_name

    @property
    def space_id(self) -> str:
        return f"clap:{self._model_name}"

    @property
    def device(self) -> str:
        return self._device

    def _on_device(self, inputs: dict[str, object]) -> dict[str, object]:
        return {key: value.to(self._device) for key, value in inputs.items()}

    def _feature_tensor(self, output):
        """Normalize the CLAP feature return shape across Transformers 4.x and 5.x."""

        if self._torch.is_tensor(output):
            return output
        pooler_output = getattr(output, "pooler_output", None)
        if self._torch.is_tensor(pooler_output):
            return pooler_output
        if isinstance(output, tuple) and output and self._torch.is_tensor(output[0]):
            return output[0]
        raise TypeError(f"unsupported CLAP feature output: {type(output).__name__}")

    def encode_text(self, text: str) -> Vector:
        inputs = self._processor(text=[text], return_tensors="pt", padding=True)
        with self._torch.inference_mode():
            output = self._model.get_text_features(**self._on_device(inputs))
            embedding = self._feature_tensor(output)[0]
        return normalize(embedding.cpu().tolist())

    def encode_track(self, track: Track) -> Vector:
        if not track.audio_path:
            raise ValueError(f"track {track.track_id!r} has no audio_path")
        return self.encode_audio_paths([track.audio_path])[0]

    def encode_audio_paths(self, paths: Sequence[str | Path]) -> list[Vector]:
        audio = [load_audio_mono(path) for path in paths]
        inputs = self._processor(
            audio=audio,
            sampling_rate=CLAP_SAMPLE_RATE,
            return_tensors="pt",
            padding=True,
        )
        with self._torch.inference_mode():
            output = self._model.get_audio_features(**self._on_device(inputs))
            embeddings = self._feature_tensor(output)
            embeddings = self._torch.nn.functional.normalize(embeddings, dim=-1)
        return embeddings.cpu().tolist()
