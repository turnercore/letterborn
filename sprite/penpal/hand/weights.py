"""One-off setup: fetch the upstream checkpoint and styles, and build the file the model loads.

Upstream has no licence, so nothing fetched here may be committed or redistributed.
"""

import hashlib
import io
import os
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

UPSTREAM = (
    "https://raw.githubusercontent.com/sjvasquez/handwriting-synthesis/"
    "5f58984c3bc793bd8930bad7012cd2008d4a4a66/"
)
CHECKPOINT = "checkpoints/model-17900.data-00000-of-00001"
CHECKPOINT_SHA256 = "046f30989097e75968b5f37ef98f25ba096d7a6e418d25c5481a648970929889"

# Where each float32 tensor sits in the checkpoint (read once from its .index file).
# Safe to hard-code because the checkpoint is pinned by hash.
TENSORS = {
    "attention_b": (12, (30,)),
    "attention_w": (372, (476, 30)),
    "lstm1_b": (171732, (1600,)),
    "lstm1_w": (190932, (476, 1600)),
    "lstm2_b": (9330132, (1600,)),
    "lstm2_w": (9349332, (876, 1600)),
    "lstm3_b": (26168532, (1600,)),
    "lstm3_w": (26187732, (876, 1600)),
    "output_b": (43006932, (121,)),
    "output_w": (43008384, (400, 121)),
}

N_STYLES = 13
WEIGHTS = Path(__file__).parent / "weights" / "hand.npz"


def fetch(path):
    with urllib.request.urlopen(UPSTREAM + path, timeout=120) as response:
        return response.read()


def build():
    checkpoint = fetch(CHECKPOINT)
    if hashlib.sha256(checkpoint).hexdigest() != CHECKPOINT_SHA256:
        raise RuntimeError(f"{CHECKPOINT} does not match the expected hash; nothing was written")

    arrays = {
        name: np.frombuffer(checkpoint, "<f4", int(np.prod(shape)), offset).reshape(shape)
        for name, (offset, shape) in TENSORS.items()
    }
    names = [f"style-{i}-{part}" for i in range(N_STYLES) for part in ("strokes", "chars")]
    with ThreadPoolExecutor(8) as pool:
        for name, data in zip(names, pool.map(lambda n: fetch(f"styles/{n}.npy"), names)):
            arrays[name] = np.load(io.BytesIO(data), allow_pickle=False)

    WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
    partial = WEIGHTS.with_suffix(f".{os.getpid()}.partial")  # setup may be running twice
    with open(partial, "wb") as f:
        np.savez(f, **arrays)
    os.replace(partial, WEIGHTS)
    return WEIGHTS
