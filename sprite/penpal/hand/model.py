"""CPU inference for a Graves-style handwriting network: text in, pen strokes out.

Three LSTM layers of 400, a 10-part Gaussian attention window over the text, and a
20-part Gaussian mixture for each pen movement.
"""

import logging
import os
import pickle
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from .text import ALPHABET
from .weights import WEIGHTS

CODES = {char: i for i, char in enumerate(ALPHABET)}
MIXTURES = 20
# Fixed, so a seed gives the same lines however many CPUs draw them.
BATCH = 4
# A line scoring worse than this has probably garbled, and is drawn again.
SMEARED = 13
ATTEMPTS = 4

log = logging.getLogger(__name__)


class WeightsMissing(RuntimeError):
    pass


class LineUnfinished(RuntimeError):
    """The model never reached the end of a line. Nothing was written."""


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def softplus(x):
    return np.logaddexp(0, x)


class Pen:
    """The state of a batch of lines being written."""

    def __init__(self, weights, codes):
        self.weights = weights
        n = len(codes)
        # Padding past the end of every line lets attention run off the text.
        width = max(map(len, codes)) + 2
        self.lengths = np.array([len(c) for c in codes])
        self.chars = np.zeros((n, width, len(ALPHABET)), np.float32)
        for i, c in enumerate(codes):
            self.chars[i, np.arange(len(c)), c] = 1
        self.positions = np.arange(width, dtype=np.float32)
        self.h = np.zeros((3, n, 400), np.float32)
        self.c = np.zeros((3, n, 400), np.float32)
        self.window = np.zeros((n, len(ALPHABET)), np.float32)
        self.kappa = np.zeros((n, 10), np.float32)
        self.phi = np.zeros((n, width), np.float32)
        self.trace = [[] for _ in codes]

    def _lstm(self, layer, inputs, rows):
        w = self.weights
        x = np.concatenate([*inputs, self.h[layer][rows]], axis=1)
        gates = x @ w[f"lstm{layer + 1}_w"] + w[f"lstm{layer + 1}_b"]
        i, j, f, o = np.split(gates, 4, axis=1)
        c = self.c[layer][rows] * sigmoid(f + 1) + sigmoid(i) * np.tanh(j)
        h = np.tanh(c) * sigmoid(o)
        self.c[layer][rows] = c
        self.h[layer][rows] = h
        return h

    def step(self, move, rows):
        """Feed one pen movement to the lines in `rows`."""
        w = self.weights
        move = move.astype(np.float32)
        h1 = self._lstm(0, (self.window[rows], move), rows)
        params = np.concatenate([self.window[rows], move, h1], axis=1)
        params = softplus(params @ w["attention_w"] + w["attention_b"])
        alpha, beta, advance = np.split(params, 3, axis=1)
        kappa = self.kappa[rows] + advance / 25
        beta = np.maximum(beta, 0.01)
        distance = kappa[:, :, None] - self.positions
        phi = (alpha[:, :, None] * np.exp(-distance * distance / beta[:, :, None])).sum(axis=1)
        window = (phi[:, None, :] @ self.chars[rows])[:, 0]
        self.kappa[rows], self.phi[rows], self.window[rows] = kappa, phi, window
        self.watch(phi, rows)
        h2 = self._lstm(1, (move, h1, window), rows)
        self._lstm(2, (move, h2, window), rows)

    def watch(self, phi, rows):
        """Note how strongly, where and how widely each line is being attended to."""
        total = phi.sum(axis=1) + 1e-9
        mean = phi @ self.positions / total
        spread = np.sqrt(np.maximum(phi @ self.positions**2 / total - mean * mean, 0))
        for row, *note in zip(rows, total, mean, spread):
            self.trace[row].append(note)

    def smear(self, row):
        """How badly attention lost its place: about 4 to 10 for a legible line, 15 up for a garbled one."""
        total, mean, spread = np.array(self.trace[row]).T
        window = np.ones(min(15, len(total)))
        window /= len(window)
        widest = np.convolve(spread, window, "valid").max()
        faintest = np.convolve(total, window, "valid").min()
        leap = np.diff(mean, prepend=mean[0]).max()
        return widest / faintest * max(1, leap)

    def sample(self, row, bias, rng):
        """The next pen movement (dx, dy, pen lifted) for one line."""
        w = self.weights
        z = (self.h[2, row] @ w["output_w"] + w["output_b"]).astype(np.float64)
        weight, sigma_x, sigma_y, rho, mu_x, mu_y = z[:-1].reshape(6, MIXTURES)
        weight = weight * (1 + bias)
        weight = np.exp(weight - weight.max())
        weight /= weight.sum()
        weight[weight < 0.01] = 0
        k = rng.choice(MIXTURES, p=weight / weight.sum())
        a, b = rng.standard_normal(2)
        r = np.tanh(rho[k])
        dx = mu_x[k] + np.exp(sigma_x[k] - bias) * a
        dy = mu_y[k] + np.exp(sigma_y[k] - bias) * (r * a + np.sqrt(1 - r * r) * b)
        lift = sigmoid(z[-1])
        return dx, dy, float(lift >= 0.01 and rng.random() < lift)


def draw_batch(weights, lines, style, bias, seeds):
    """Draw lines side by side. Returns (pen movements, score) per line; a lower score is better."""
    prime = weights[f"style-{style}-strokes"]
    prime_text = weights[f"style-{style}-chars"].tobytes().decode()
    codes = [[CODES[c] for c in f"{prime_text} {line}\0"] for line in lines]
    pen = Pen(weights, codes)
    rngs = [np.random.default_rng(seed) for seed in seeds]

    everyone = np.arange(len(lines))
    for move in prime:
        pen.step(np.repeat(move[None], len(lines), axis=0), everyone)
    pen.trace = [[] for _ in lines]

    strokes = [[] for _ in lines]
    closing = [False] * len(lines)  # drawing the last letter's crossbar or dot
    complete = [False] * len(lines)
    rows = everyone
    while len(rows):
        moves = np.array([pen.sample(row, bias, rngs[row]) for row in rows])
        attending = pen.phi[rows].argmax(axis=1)
        going = []
        for row, move, at in zip(rows, moves, attending):
            line, drawn = lines[row], strokes[row]
            end = pen.lengths[row] - 1
            if not closing[row] and at >= end and drawn and drawn[-1][2]:
                # The pen has lifted at the end of the text. A step back to the left
                # from one of these letters is its missing crossbar or dot.
                closing[row] = line[-1] in "fijtx" and move[0] < 0
                complete[row] = not closing[row]
            if not complete[row]:
                drawn.append(move)
                complete[row] = closing[row] and bool(move[2])
            going.append(not complete[row] and len(drawn) < 80 * len(line) + 100)
        rows = rows[going]
        if len(rows):
            pen.step(moves[going], rows)

    results = []
    for row, drawn in enumerate(strokes):
        drawn = np.array(drawn).reshape(-1, 3)
        # Up to its first lift, the pen is still finishing the priming text.
        drawn = drawn[drawn[:, 2].argmax() + 1 :] if drawn[:, 2].any() else drawn[:0]
        ok = complete[row] and len(drawn) and pen.trace[row]
        results.append((drawn, pen.smear(row) if ok else np.inf))
    return results


def draw_lines(lines, style, bias, seed=None):
    """Draw each line in parallel, redrawing only those that garbled.

    Returns one (n, 3) array of pen movements per line.
    """
    if not WEIGHTS.exists():
        raise WeightsMissing(f"{WEIGHTS} is missing; run: python -m penpal.hand setup")

    # One single-threaded process per CPU. Plain subprocesses, because multiprocessing
    # would re-import the caller's main module.
    env = dict(os.environ)
    for name in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        env[name] = "1"
    root = str(Path(__file__).parents[2])
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [root, env.get("PYTHONPATH")]))

    def run(job):
        done = subprocess.run(
            [sys.executable, "-m", "penpal.hand.model"],
            input=pickle.dumps(job), capture_output=True, env=env,
        )
        if done.returncode:
            raise RuntimeError("drawing failed: " + done.stderr.decode(errors="replace"))
        return pickle.loads(done.stdout)

    seeds = np.random.SeedSequence(seed).spawn(len(lines))
    best = [(None, np.inf)] * len(lines)
    todo = sorted(range(len(lines)), key=lambda i: -len(lines[i]))
    with ThreadPoolExecutor(len(os.sched_getaffinity(0))) as pool:
        for _ in range(ATTEMPTS):
            batches = [todo[i : i + BATCH] for i in range(0, len(todo), BATCH)]
            jobs = [
                ([lines[i] for i in batch], style, bias, [seeds[i].spawn(1)[0] for i in batch])
                for batch in batches
            ]
            for batch, results in zip(batches, pool.map(run, jobs)):
                for i, result in zip(batch, results):
                    if best[i][0] is None or result[1] < best[i][1]:
                        best[i] = result
            todo = [i for i in todo if best[i][1] > SMEARED]
    if any(score == np.inf for _, score in best):
        raise LineUnfinished(f"a line was never drawn to its end in {ATTEMPTS} tries; use another seed or reword it")
    if todo:
        log.warning("%d of %d lines may be hard to read", len(todo), len(lines))
    return [strokes for strokes, _ in best]


if __name__ == "__main__":
    with np.load(WEIGHTS) as data:
        loaded = dict(data)
    pickle.dump(draw_batch(loaded, *pickle.load(sys.stdin.buffer)), sys.stdout.buffer)
