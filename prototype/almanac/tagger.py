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
# A closer look at what the first two lists make look private: what such photos mostly were when people went through them, such as uniforms, tents and a
# child on somebody's arm. It says what a photo is called and which pile it is in, and with the "balanced" filter also whether it is held back.
BESIDE = ["soldiers in camouflage uniforms", "people sitting together in a tent", "an adult holding a dressed child outdoors", "a parent carrying a baby on the back or in a sling",
          "an adult reading to a child in a chair", "a grandparent with a child on the lap", "a child eating at a table", "people in traditional clothes", "a wedding or a religious ceremony",
          "people hugging", "a person wrapped in a blanket or shawl", "a close-up of a baby's face", "a dressed baby in a crib or car seat", "people hiking with backpacks", "people in a car",
          "a person in shorts and a t-shirt", "a crowd at an event", "a person cooking", "a person sitting on a couch", "a person lying on grass or sand", "people on a boat",
          "a climber on a rock wall", "a person doing yoga or exercise", "hands doing work", "a flower or a plant", "a piece of cloth or bedding", "a statue or a painting of a person",
          "an old photograph of a family", "a waterfall or a river", "the inside of a temple or church", "a garden or a field", "a night scene with lights", "a person with a hat and sunglasses",
          "a kitchen", "a bathroom without people", "a window with curtains", "food in a pan", "a dog or cat on a bed", "a child playing with toys", "a school class or a team"]
BARE = {"Undressed", "In the bath", "Underwear"}  # held back at the least sign
LIKELY, BARELY, NAMED, UNSURE = 0.2, 0.05, 0.5, "Unclear"  # below the first it is probably fine; below the third the filter does not know what it sees, and says so
# Never memories: screenshots, and papers with text. The scenes are what a photo is instead, also when it has words in it.
SCREENS = ["a screenshot of a phone", "a screenshot of a private chat", "a screenshot of a website or app", "a screenshot of a map",
           "a screenshot of a social media post"]
PAPERS = ["a printed document or letter", "a passport or identity card", "a bank card, bank statement or tax form",
          "a medical report or prescription", "a receipt", "a form filled in by hand", "a page with handwriting",
          "a printed page of a book", "a ticket or boarding pass", "a business card", "a whiteboard or slide with text",
          "a barcode, QR code or product label"]
_WORDS = {"a screenshot of a website or app", "a printed document or letter", "a product label", "a receipt", "a computer screen",
          "a printed page or a book", "a page with handwriting", "a phone screen with a map, weather or app"}
SCENES = [x for x in ORDINARY + EVERYDAY if x not in _WORDS] + [
    "a cockpit with instruments and screens", "a road sign or trail sign", "a museum display with a label",
    "a restaurant menu on a table", "a shop front with a sign", "a computer screen on a desk"] + [
    x for x, label in PRIVATE.items() if label not in ("Identity papers", "Bank or tax", "Medical papers", "Private chat")]
PRINTS = ["an open photo album with old printed photographs", "old printed photographs in a photo album page", "a hand holding an old printed photograph",
          "printed photographs laid out on a table"]
NOT_PRINTS = ["a framed picture on a wall", "a painting or drawing", "a poster or an advertisement", "a museum exhibit", "a collage of pictures",
              "an open book or magazine with pictures", "an old faded photograph from the 1980s", "a photograph of a photograph"]
MEALS = ["a plate of food", "people eating at a restaurant table", "a cup of coffee or tea", "street food at a stall"]
# A photo of a phone, a monitor or a strip of film that shows a picture: a note or a copy of it, not a memory. The second list is what such a photo
# is easily taken for, from hands with a ring to old machines.
SHOWING = ["a photo on the screen of a phone lying on a table", "a phone or tablet screen showing a picture", "a phone screen showing a film strip", "a strip of film negatives",
           "photographic slides in cardboard frames", "a computer monitor or laptop screen filling the picture"]
NOT_SHOWING = ["a hand holding a phone that shows a picture", "a television screen showing a picture", "a person looking at a phone", "a person taking a photo with a phone", "hands with henna",
               "a hand with a ring", "a shop counter", "people working at a computer", "a drone controller or a camera", "an old machine", "a pet on a lap", "a glass window with reflections"]
SHOWS, ALSO, NEAR = 0.6, 0.3, 300  # sure enough by itself; enough within so many seconds of a sure one, since they are taken in a row
PAPER_LABELS = {"Identity papers", "Bank or tax", "Medical papers", "Private chat"}
SOME_TEXT, MUCH_TEXT = 20, 100  # characters Immich read in the photo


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

    def closer(self, vecs: np.ndarray) -> tuple[list[str], np.ndarray, np.ndarray]:
        """(what it resembles, or "Unclear", score, held back by the balanced filter too) per photo that private() holds back."""
        seen, labels = vecs.any(1), list(PRIVATE.values())
        logits = 100 * vecs @ self.text([*PRIVATE, *ORDINARY, *EVERYDAY, *BESIDE]).T
        p = np.exp(logits - logits.max(1, keepdims=True))
        p = p[:, :len(PRIVATE)] / p.sum(1, keepdims=True)
        score = np.where(seen, p.sum(1), 1.0)
        bare = p[:, [k for k, x in enumerate(labels) if x in BARE]].sum(1)
        return (["Not checked yet" if not ok else labels[k] if x >= NAMED else UNSURE for k, ok, x in zip(p.argmax(1), seen, score)], score, (score > LIKELY) | (bare > BARELY))

    def not_a_memory(self, vecs: np.ndarray, text: np.ndarray, camera: np.ndarray) -> tuple[list[str | None], np.ndarray]:
        """("screenshot", "document" or None, how sure) per photo. text: characters read in it. A photo a camera took is
        never a screenshot, and without readable text nothing is a document."""
        logits = 100 * vecs @ self.text([*SCREENS, *PAPERS, *SCENES]).T
        p = np.exp(logits - logits.max(1, keepdims=True))
        p /= p.sum(1, keepdims=True)
        screen, both = p[:, :len(SCREENS)].sum(1), p[:, :len(SCREENS) + len(PAPERS)].sum(1)
        shot = vecs.any(1) & (screen > 0.5) & ~camera & (text >= SOME_TEXT)
        paper = vecs.any(1) & (both > 0.5) & (text >= MUCH_TEXT)
        return ["screenshot" if s else "document" if d else None for s, d in zip(shot, paper)], both

    def meal(self, vecs: np.ndarray) -> bool:
        """Whether something in these photos looks like food or drink."""
        logits = 100 * vecs @ self.text(SCENES + MEALS).T
        p = np.exp(logits - logits.max(1, keepdims=True))
        food = [n for n, x in enumerate(SCENES + MEALS) if x in MEALS or x == "food on a table"]
        return bool((p[:, food].sum(1) / p.sum(1) > 0.3).any())

    def prints(self, vecs: np.ndarray) -> np.ndarray:
        """Photos taken of printed photographs, as when a family copies its old albums. On one set of 104 such photos it found 98."""
        logits = 100 * vecs @ self.text([*PRINTS, *SCENES, *PAPERS, *SCREENS, *NOT_PRINTS]).T
        p = np.exp(logits - logits.max(1, keepdims=True))
        return vecs.any(1) & (p[:, :len(PRINTS)].sum(1) / p.sum(1) > 0.5)

    def showing(self, vecs: np.ndarray, when: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """(photos of a screen or of film, how sure). when: seconds."""
        logits = 100 * vecs @ self.text([*SHOWING, *NOT_SHOWING, *SCENES, *MEALS, *PRINTS, *NOT_PRINTS, *PAPERS, *SCREENS]).T
        p = np.exp(logits - logits.max(1, keepdims=True))
        sure = np.where(vecs.any(1), p[:, :len(SHOWING)].sum(1) / p.sum(1), 0.0)
        found, times = sure >= SHOWS, np.sort(when[sure >= SHOWS])
        for i in np.flatnonzero((sure >= ALSO) & ~found):
            found[i] = np.searchsorted(times, when[i] + NEAR, "right") > np.searchsorted(times, when[i] - NEAR)
        return found, sure

    def tags(self, mean: np.ndarray, names: dict[str, str], top=6) -> str:
        logits = 100 * self.text(list(names.values())) @ mean
        p = np.exp(logits - logits.max())
        p /= p.sum()
        return ", ".join(f"{list(names.values())[i]} {p[i]:.2f}" for i in np.argsort(-p)[:top])
