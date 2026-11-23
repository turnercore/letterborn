<img src="assets/icon.svg" width="64" height="64" alt="">

# Pen Pal

AI pen pals who live on a Fly Sprite and answer letters in their own handwriting. See [SPEC.md](SPEC.md).

Created in [T3 Code](https://t3.codes).

## Handwriting

`sprite/penpal/hand` turns text into handwritten A4 pages on a plain CPU. A 3-page letter takes about 10 to 20 seconds on 8 cores.

Set up, once, from the repo root. This fetches about 45 MB and needs Python 3.11 or later:

```sh
python3 -m venv sprite/.venv && sprite/.venv/bin/pip install -e "sprite[test]" && sprite/.venv/bin/python -m penpal.hand setup
```

Render a sample letter to `out/page-1.png`, `page-2.png`, `page-3.png` and `letter.pdf`:

```sh
sprite/.venv/bin/python -m penpal.hand render sprite/tests/sample-letter.txt out --style 7 --max-pages 3
```

Add `--to "Erika Mustermann" "Beispielstr. 1" "10115 Berlin" "GERMANY"` for the paper variant, which follows [Pingen's layout for an address on the left](https://help.pingen.com/en/templates-and-postal-requirements/layout-requirements). The address is typed on the PDF only, never on the page images. Write the country in capitals on the last line when the letter goes abroad. `--help` lists the rest.

From Python:

```python
from penpal.hand import render_letter

letter = render_letter(text, "out", style=7, bias=0.8)  # letter.pages, letter.pdf
letter = render_letter(text, "out", style=7, bias=0.8, variant="paper", recipient=["Erika Mustermann", ...])
```

- **Length.** `max_pages` is 1 to 4, 2 unless said. Longer text raises `LetterTooLong` before anything is drawn; nothing is ever cut short. Ask for at most `WORDS_PER_PAGE` words a page. Lines are spaced to fill the pages used, as far as looks natural.
- **Paper.** The first page is written around the address: across the top, beside it, then below. `place="Jiangyou, Sichuan"` (`--place`) goes at the top right.
- **Text.** A newline is a new line, a blank line a new paragraph. The last short line before any P.S. is the signature. The model has no accents, no capital Q, X or Z and little punctuation, so text is rewritten to fit: `Zoë paid €5` becomes `zoe paid 5 euros`, and emoji are dropped.
- **Pages.** A4 at 300 dpi (2480 x 3508), 16-colour PNG, 65 to 240 KB each; the PDF is about 1.2 MB. Four pages and the PDF stay under AgentMail's 6 MB.
- **Styles.** 0 to 12; style 2 is joined-up and often garbled, so choose from `RELIABLE_STYLES`. Bias runs from 0.6 (loose) to 0.95 (tidy).
- **Garbled lines.** Each line is drawn once. If the model loses its place in the text the line is drawn again, up to 3 more times, and the best is kept. A line that never reaches its end raises `LineUnfinished`.

The model and styles are from [sjvasquez/handwriting-synthesis](https://github.com/sjvasquez/handwriting-synthesis), an implementation of Alex Graves' [Generating Sequences with Recurrent Neural Networks](https://arxiv.org/abs/1308.0850). The inference code here is our own. **That repo has no licence and its training data is for research only**, so the weights are fetched from it at setup, live in the git-ignored `sprite/penpal/hand/weights/`, and must never be committed or redistributed.

Tests: `cd sprite && .venv/bin/python -m pytest`. Those that need the weights skip without them.
