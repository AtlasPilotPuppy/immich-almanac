"""Local text matching with Immich's own CLIP model: hints for the detector, and the check for private photos."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import numpy as np

from almanac.moments.segment import unit

MODEL = "ViT-B-32__openai"  # must be the model Immich made its vectors with
PRIVATE = {"a nude or partly undressed person": "Undressed", "a baby or child in the bath": "In the bath",
           "a person in underwear": "Underwear", "a woman breastfeeding": "Breastfeeding",
           "a childbirth or hospital delivery photo": "Birth or hospital", "a wound, rash or medical photo": "Wound or medical",
           "a passport or identity card": "Identity papers", "a bank card, bank statement or tax form": "Bank or tax",
           "a medical report or prescription": "Medical papers", "a screenshot of a private chat": "Private chat"}
ORDINARY = ["people smiling at the camera", "a landscape", "a group of friends", "a building", "food on a table",
            "a child playing outdoors", "a street", "people at a party", "an animal", "people in winter clothes",
            "people at the beach", "a room in a house", "a car", "a portrait of a person",
            "a screenshot of a website or app", "a computer screen", "a printed document or letter",
            "a product label", "a receipt"]
# What the first list has no words for, so that such photos drift to the private side. Only used to put likely mistakes first
# when a person reviews: which photos are held back does not depend on it.
EVERYDAY = ["a dressed baby or toddler held by an adult", "a family at home on a sofa", "a person sleeping or resting in a tent or bed",
            "people swimming at a pool or lake", "a person in sports clothing", "a selfie close to the face", "a pet",
            "a bedroom or hotel room", "a cockpit or the inside of a small plane", "the view from a plane window", "an airplane",
            "people skiing or in the snow", "a map, a sign or a notice board", "a printed page or a book", "a page with handwriting",
            "a phone screen with a map, weather or app", "a product or a tool on a table", "a blurry or dark photo",
            "a hand holding something", "a tent or campsite", "mountains or a trail"]
HOLD = 0.3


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

    def private(self, vecs: np.ndarray) -> tuple[np.ndarray, list[str], np.ndarray]:
        """(held back, what it resembles, score) per photo. A photo without a vector is held back too.
        This is a filter, not a guarantee: a person still looks before anything is sent."""
        def share(ordinary):
            logits = 100 * vecs @ self.text([*PRIVATE, *ordinary]).T
            p = np.exp(logits - logits.max(1, keepdims=True))
            return p[:, :len(PRIVATE)] / p.sum(1, keepdims=True)
        first, seen, labels = share(ORDINARY), vecs.any(1), list(PRIVATE.values())
        return ((first.sum(1) > HOLD) | ~seen, [labels[k] if ok else "Not checked yet" for k, ok in zip(first.argmax(1), seen)],
                np.where(seen, share([*ORDINARY, *EVERYDAY]).sum(1), 1.0))

    def tags(self, mean: np.ndarray, names: dict[str, str], top=6) -> str:
        logits = 100 * self.text(list(names.values())) @ mean
        p = np.exp(logits - logits.max())
        p /= p.sum()
        return ", ".join(f"{list(names.values())[i]} {p[i]:.2f}" for i in np.argsort(-p)[:top])
