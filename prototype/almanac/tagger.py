"""Local text matching with Immich's own CLIP model: hints for the detector, and the check for private photos."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import numpy as np

from almanac.moments.segment import unit

MODEL = "ViT-B-32__openai"  # must be the model Immich made its vectors with
PRIVATE = ["a nude or partly undressed person", "a baby or child in the bath", "a person in underwear",
           "a woman breastfeeding", "a childbirth or hospital delivery photo", "a wound, rash or medical photo",
           "a passport or identity card", "a bank card, bank statement or tax form",
           "a medical report or prescription", "a screenshot of a private chat"]
ORDINARY = ["people smiling at the camera", "a landscape", "a group of friends", "a building", "food on a table",
            "a child playing outdoors", "a street", "people at a party", "an animal", "people in winter clothes",
            "people at the beach", "a room in a house", "a car", "a portrait of a person",
            "a screenshot of a website or app", "a computer screen", "a printed document or letter",
            "a product label", "a receipt"]


class Tagger:
    def __init__(self, url: str | None, folder: Path, model: str = MODEL):
        self.url, self.folder, self.model = url, folder, model
        self._known: dict[tuple, np.ndarray] = {}

    def text(self, phrases: list[str]) -> np.ndarray:
        """One vector per phrase. Kept on disk, so the service is needed only for new phrases."""
        if tuple(phrases) in self._known:
            return self._known[tuple(phrases)]
        out = []
        self.folder.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=120) as client:
            for phrase in phrases:
                path = self.folder / (hashlib.sha256(f"{self.model}|{phrase}".encode()).hexdigest()[:24] + ".npy")
                if not path.exists():
                    if not self.url:
                        raise RuntimeError("ml_url is not set: private photos cannot be looked for")
                    r = client.post(self.url + "/predict", data={"text": f"a photo of {phrase}", "entries": json.dumps(
                        {"clip": {"textual": {"modelName": self.model}}})})
                    r.raise_for_status()
                    np.save(path, unit(np.array(json.loads(r.json()["clip"]), np.float32)))
                out.append(np.load(path))
        self._known[tuple(phrases)] = np.stack(out)
        return self._known[tuple(phrases)]

    def private(self, vecs: np.ndarray, over=0.3) -> np.ndarray:
        """True where a photo looks more private than ordinary. A photo without a vector counts as private.
        This is a filter, not a guarantee: a person still looks before anything is sent."""
        logits = 100 * vecs @ self.text(PRIVATE + ORDINARY).T
        p = np.exp(logits - logits.max(1, keepdims=True))
        return (p[:, :len(PRIVATE)].sum(1) / p.sum(1) > over) | ~vecs.any(1)

    def tags(self, mean: np.ndarray, names: dict[str, str], top=6) -> str:
        logits = 100 * self.text(list(names.values())) @ mean
        p = np.exp(logits - logits.max())
        p /= p.sum()
        return ", ".join(f"{list(names.values())[i]} {p[i]:.2f}" for i in np.argsort(-p)[:top])
