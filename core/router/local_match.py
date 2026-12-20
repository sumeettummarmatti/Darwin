"""A small sentence model that runs inside this server. It compares a message with example sentences and returns
how close each one is. It writes nothing, decides nothing, and no text leaves the machine, so there is no provider
to pay or to send data to. What the numbers mean is decided by the ``understanding`` pack.

The two model files are fetched once (``python -m tools.fetch_match_model``) and checked against the fingerprints
below before use. Without them, or without the ``match`` extra installed, the chat works on its rules alone.
"""

from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path
from typing import Any

MODEL = "BAAI/bge-small-en-v1.5"          # MIT licence; ONNX export by Qdrant (Apache-2.0)
SOURCE = "https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q/resolve/aa8f8b060edb00e03bfdd08813a2949946c8ba55"
FILES = {
    "model_optimized.onnx": "51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431",
    "tokenizer.json": "d241a60d5e8f04cc1b2b3e9ef7a4921b27bf526d9f6050ab90f9267a1f9e5c66",
}


def model_dir() -> Path:
    return Path(os.environ.get("SETU_MATCH_MODEL") or Path.home() / ".cache" / "hr-autopilot" / "bge-small-en-v1.5")


def verified(folder: Path) -> bool:
    return all((folder / name).is_file() and hashlib.sha256((folder / name).read_bytes()).hexdigest() == want
               for name, want in FILES.items())


class LocalMatcher:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model: tuple[Any, Any] | None = None
        self._tried = False
        self._examples: dict[str, tuple[list[tuple[str, str]], Any]] = {}

    def _load(self) -> tuple[Any, Any] | None:
        with self._lock:
            if not self._tried:
                self._tried = True
                folder = model_dir()
                try:
                    import onnxruntime
                    from tokenizers import Tokenizer
                except ImportError:
                    return None
                if verified(folder):
                    options = onnxruntime.SessionOptions()
                    options.intra_op_num_threads = 1
                    options.enable_cpu_mem_arena = False      # keeps memory low; messages are short
                    tokenizer = Tokenizer.from_file(str(folder / "tokenizer.json"))
                    tokenizer.enable_truncation(128)
                    tokenizer.no_padding()
                    self._model = (tokenizer, onnxruntime.InferenceSession(
                        str(folder / "model_optimized.onnx"), options, providers=["CPUExecutionProvider"]))
            return self._model

    @property
    def available(self) -> bool:
        return self._load() is not None

    def _vector(self, text: str) -> Any:
        import numpy as np
        tokenizer, session = self._load()      # type: ignore[misc]
        words = tokenizer.encode(text.lower())
        given = {"input_ids": words.ids, "attention_mask": words.attention_mask, "token_type_ids": words.type_ids}
        first = session.run(None, {name: np.array([ids], dtype=np.int64) for name, ids in given.items()})[0][0][0]
        return first / np.linalg.norm(first)

    def scores(self, text: str, examples: dict[str, list[str]]) -> dict[str, float]:
        """For each meaning, the average closeness of its two nearest examples (0 to 1)."""
        import numpy as np
        version = repr(examples)        # a reloaded policy file is compared by content, so an edit is picked up
        if version not in self._examples:
            rows = [(meaning, sentence) for meaning, sentences in examples.items() for sentence in sentences]
            self._examples = {version: (rows, np.array([self._vector(sentence) for _, sentence in rows]))}
        rows, vectors = self._examples[version]
        near: dict[str, list[float]] = {}
        for (meaning, _), closeness in zip(rows, vectors @ self._vector(text)):
            near.setdefault(meaning, []).append(float(closeness))
        return {meaning: round(sum(sorted(v)[-2:]) / len(v[-2:]), 4) for meaning, v in near.items()}
