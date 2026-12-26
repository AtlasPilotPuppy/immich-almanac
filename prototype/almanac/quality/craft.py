"""What the pixels say about a photo beyond sharpness: tones, noise, colour, a leaning horizon, where the eye goes. Facts, not verdicts;
which of them agree with people is in docs/pipeline/quality-gate.md. Needs only numpy and Pillow."""
from __future__ import annotations

import numpy as np
from PIL import Image

LEAN = 12                 # degrees: lines leaning more than this are drawn that way by the scene
THROUGH, CLEAR = 0.85, 0.3  # a horizon runs through so much of the width, and by so much more than lines at other angles


def _blocks(a: np.ndarray, n: int) -> np.ndarray:
    h, w = a.shape[0] // n, a.shape[1] // n
    return a[:h * n, :w * n].reshape(h, n, w, n).swapaxes(1, 2).reshape(h, w, n * n)


def tones(g: np.ndarray) -> dict:
    low, dark, mid, bright, high = (float(x) / 255 for x in np.percentile(g, (1, 5, 50, 95, 99)))
    return {"mid": mid, "contrast": bright - dark, "range": high - low}


def noise(g: np.ndarray) -> float:
    """Grain in the flattest tenth of the picture, where no detail can be mistaken for it. 1 is hardly visible, 4 and more is."""
    d = (g[:-1, :-1] - g[1:, :-1] - g[:-1, 1:] + g[1:, 1:]) / 2
    b = _blocks(d, 16)
    level = _blocks(g[:-1, :-1], 16).mean(2)
    fine = (level > 15) & (level < 240)      # clipped parts have no grain at all
    return float(np.percentile(b.std(2)[fine], 10)) if fine.sum() > 20 else 0.0


def colour(rgb: np.ndarray) -> dict:
    """vivid: Hasler and Suesstrunk's colourfulness, 0 grey, 100 very strong. cast: how far nearly grey parts are from grey; warm above 0."""
    r, g, b = (rgb[..., i].astype(np.float32) for i in range(3))
    rg, yb = r - g, (r + g) / 2 - b
    vivid = np.hypot(rg.std(), yb.std()) + 0.3 * np.hypot(rg.mean(), yb.mean())
    light = (r + g + b) / 3
    grey = (rgb.max(2).astype(int) - rgb.min(2) < 40) & (light > 40) & (light < 235)
    warm = float((r - b)[grey].mean()) if grey.mean() > 0.05 else 0.0
    return {"vivid": float(vivid), "warm": warm}


def lean(g: np.ndarray) -> float | None:
    """By how many degrees a horizon leans, clockwise above 0. None: there is no single line, long and clear enough to be one.

    At the right angle the edge points of a long line all fall on one spot when the picture is seen along it."""
    soft = (g[1:-1, :-2] + 2 * g[1:-1, 1:-1] + g[1:-1, 2:]) / 4
    down, side = soft[2:, 1:-1] - soft[:-2, 1:-1], soft[1:-1, 2:] - soft[1:-1, :-2]
    force = np.where(np.abs(down) > 2 * np.abs(side), np.abs(down), 0)
    ys, xs = np.nonzero(force > max(12.0, float(np.percentile(force, 95))))
    if len(xs) < 200:
        return None
    w, turns = force.shape[1], np.radians(np.arange(-LEAN, LEAN + 0.25, 0.5))
    reach = []
    for t in turns:
        spot = np.round(ys * np.cos(t) - xs * np.sin(t)).astype(int)
        spot -= spot.min()
        # how many of 24 upright strips the line crosses: one that runs through, not many short ones side by side
        crossed = np.zeros((spot.max() + 2, 24), bool)
        crossed[spot, xs * 24 // w] = True
        reach.append((crossed[:-1] | crossed[1:]).sum(1).max() / 24)
    reach = np.array(reach)
    k = int(reach.argmax())
    if reach[k] < THROUGH or reach[k] - np.median(reach) < CLEAR or not 0 < k < len(turns) - 1:
        return None
    return float(np.degrees(turns[reach >= reach[k] - 0.02].mean()))


def eye(g: np.ndarray) -> dict:
    """Where the eye goes first: the spectral residual of Hou and Zhang. x, y: its middle, 0 to 1. size: share of the picture. calm: how
    little there is to see elsewhere, 1 is an empty background."""
    small = np.asarray(Image.fromarray(g.astype(np.uint8)).resize((64, 64), Image.Resampling.BOX), np.float32)
    f = np.fft.fft2(small)
    size = np.log(np.abs(f) + 1e-6)
    pad = np.pad(size, 1, mode="wrap")
    mean = sum(pad[i:i + 64, j:j + 64] for i in range(3) for j in range(3)) / 9
    m = np.abs(np.fft.ifft2(np.exp(size - mean + 1j * np.angle(f)))) ** 2
    blur = np.exp(-(np.arange(-7, 8) ** 2) / 18)
    for axis in (0, 1):
        m = np.apply_along_axis(lambda v: np.convolve(np.pad(v, 7, mode="edge"), blur / blur.sum(), "valid"), axis, m)
    m /= m.sum()
    on = m > 2 * m.mean()
    ys, xs = np.mgrid[0:64, 0:64] / 63
    w = m * on
    total = float(w.sum()) or 1.0
    return {"x": float((w * xs).sum() / total), "y": float((w * ys).sum() / total), "size": float(on.mean()), "calm": total}


def read(image: Image.Image) -> dict:
    """image: upright, colour, already at the size every photo is measured at."""
    rgb = np.asarray(image.convert("RGB"))
    g = np.asarray(image.convert("L"), np.float32)
    small = g[: g.shape[0] // 2 * 2, : g.shape[1] // 2 * 2]
    half = (small[::2, ::2] + small[1::2, ::2] + small[::2, 1::2] + small[1::2, 1::2]) / 4   # lines, without the grain
    said = {**tones(g), "noise": noise(g), **colour(rgb[::2, ::2]), "lean": lean(half), "eye": eye(g)}
    flip = np.asarray(image.convert("L").resize((48, 48), Image.Resampling.BOX), np.float32)
    said["mirror"] = float(np.corrcoef(flip.ravel(), flip[:, ::-1].ravel())[0, 1]) if flip.std() > 1 else 0.0
    return said
