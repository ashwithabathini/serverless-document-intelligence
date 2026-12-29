"""OCR stand-in: character-level corruption of rendered document text.

There is no real OCR engine in this repo. To keep the extraction stage
honest, documents pass through a seeded corruption model that mimics
common OCR errors: digit/letter confusions (0/O, 1/l, 5/S, 8/B, 6/G),
dropped characters, and occasional spacing glitches, at a configurable
character error rate (CER). Extraction accuracy is then measured against
ground truth at a stated CER, instead of on clean text only.

In production this stage is a real OCR/document-intelligence service
(e.g. Azure AI Document Intelligence) behind the same interface:
text in, text out.
"""

from __future__ import annotations

import random

CONFUSIONS = {
    "0": "O",
    "O": "0",
    "1": "l",
    "l": "1",
    "5": "S",
    "S": "5",
    "8": "B",
    "B": "8",
    "6": "G",
    "e": "c",
    "a": "o",
    "i": "1",
    ":": ";",
    ".": ",",
    "-": "–",
}


def corrupt(text: str, cer: float = 0.02, seed: int = 0) -> str:
    """Apply OCR-like corruption at roughly `cer` character error rate."""
    rng = random.Random(seed)
    out = []
    for ch in text:
        if ch == "\n" or rng.random() >= cer:
            out.append(ch)
            continue
        roll = rng.random()
        if ch in CONFUSIONS and roll < 0.7:
            out.append(CONFUSIONS[ch])
        elif roll < 0.85:
            continue  # dropped character
        elif ch == " ":
            out.append("  ")  # spacing glitch
        else:
            out.append(ch)
    return "".join(out)
