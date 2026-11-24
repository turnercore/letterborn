<img src="assets/icon.svg" width="64" height="64" alt="">

# Letterborn

AI pen pals who live on a Fly Sprite and answer letters in their own handwriting. See [SPEC.md](SPEC.md).

Created in [T3 Code](https://t3.codes).

## Install

[![Deploy to Fly.io](https://img.shields.io/badge/Deploy%20to-Fly.io-8b5cf6)](#install)

You need a [Fly.io](https://fly.io) account with a card on it and a Sprites token from [sprites.dev/account](https://sprites.dev/account). On macOS or Linux, paste:

```sh
curl -fsSL https://raw.githubusercontent.com/turnercore/letterborn/main/install.sh | sh
```

It installs the Fly command line tool if you don't have it, signs you in, and asks for an app name, an admin password and the Sprites token. Then it deploys the control app and prints the address where the setup wizard starts.

**To update**, paste it again and give the same app name. That updates the web page, the daily ping and, if the pen pals have a home, the code in it. Nothing they have written is touched.

**To go back a day**, restore a checkpoint: `sprite checkpoint list -s letterborn`, then `sprite restore -s letterborn <id>`. Everything since then is lost, letters as well. One is made after every daily run that finishes, and the last five are kept, so what you delete is still in them for that long. They are on the same Sprite, so they are not a backup of it.

What it creates on Fly:

| What | Costs while idle |
|---|---|
| A web Machine: the wizard and control panel. It stops when nobody is visiting | Only its stored image |
| A ping Machine, started once a day, for as long as the run goes. Its first start sets the time of day | Only its stored image |
| A Sprite named `letterborn`, made by the wizard: the pen pals' home | Only its stored files |

The control app stores nothing. It holds two Fly secrets, `ADMIN_PASSWORD` and `SPRITES_TOKEN`; everything else is on the Sprite. Anyone with your Sprites token controls your Sprites, so don't share it. To change either secret, run the command with `PENPAL_ADMIN_PASSWORD` or `PENPAL_SPRITES_TOKEN` set.

**To remove it all:** `fly apps destroy <app>`, then delete the Sprite on [sprites.dev](https://sprites.dev). Deleting the Sprite deletes your pen pals.

To run the installer unattended, see the top of [install.sh](install.sh).

## The control app

`control/` is one image with two commands: `python -m control web` and `python -m control ping`. Tests, from the repo root:

```sh
python3 -m venv .venv && .venv/bin/pip install -r control/requirements.txt pytest && .venv/bin/python -m pytest control
```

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

Add `--to "Erika Mustermann" "Beispielstr. 1" "10115 Berlin" "GERMANY" --from Guanglu` for the paper variant, whose cover sheet follows [Pingen's layout for an address on the left](https://help.pingen.com/en/templates-and-postal-requirements/layout-requirements). Write the country in capitals on the last line when the letter goes abroad. `--help` lists the rest.

From Python:

```python
from penpal.hand import render_letter

letter = render_letter(text, "out", style=7, bias=0.8)  # letter.pages, letter.pdf
letter = render_letter(text, "out", style=7, bias=0.8, variant="paper", recipient=["Erika Mustermann", ...], name="Guanglu")
```

- **Length.** `max_pages` is 1 to 4, 2 unless said. Longer text raises `LetterTooLong` before anything is drawn; nothing is ever cut short. Ask for at most `WORDS_PER_PAGE` words a page. Lines are spaced to fill the pages used, as far as looks natural.
- **Paper.** The PDF is a cover sheet, its blank back, then the letter. The cover has the typed address, the portrait (`portrait=`, optional) with the letter's own signature on it, who it is from and the service's wordmark (`hand/letterborn.json`, strokes in mm). `place="Jiangyou, China"` goes on the cover and at the letter's top right. `letter.pages` are the letter's own pages, without cover or address, and `max_pages` counts only those. `colour=True` is blue ink and a colour portrait; otherwise black and grey. The cover's type is Besley (OFL, in `hand/fonts`).
- **Texture.** The page images, which are only for screens, have warm paper behind the ink: `hand/texture.png`, a 512 px tile without seams, which can also be a CSS background. The PDF stays plain white. `texture=False` leaves it out of the images.
- **Strokes.** `page-1.json` has the strokes of `page-1.png`, to draw a page on a screen as it was written: `{size, pen_width, ink, strokes}`, in mm from the top left with y down, each stroke a list of `[x, y]`, in writing order. Round caps and joins. One point is a dot, two or three are joined by straight lines, and through more goes a uniform Catmull-Rom curve with its ends doubled. Points are evenly spaced in time.
- **Text.** A newline is a new line, a blank line a new paragraph. The last short line before any P.S. is the signature. The model has no accents, no capital Q, X or Z and little punctuation, so text is rewritten to fit: `Zoë paid €5` becomes `zoe paid 5 euros`, and emoji are dropped.
- **Pages.** A4 at 300 dpi (2480 x 3508), 25-colour PNG, up to about 0.6 MB each; the PDF is about 1.2 MB. Four pages and the PDF stay under AgentMail's 6 MB.
- **Styles.** 0 to 12; style 2 is joined-up and often garbled, so choose from `RELIABLE_STYLES`. Bias runs from 0.6 (loose) to 0.95 (tidy).
- **Garbled lines.** Each line is drawn once. If the model loses its place in the text the line is drawn again, up to 3 more times, and the best is kept. A line that never reaches its end raises `LineUnfinished`.

The model and styles are from [sjvasquez/handwriting-synthesis](https://github.com/sjvasquez/handwriting-synthesis), an implementation of Alex Graves' [Generating Sequences with Recurrent Neural Networks](https://arxiv.org/abs/1308.0850). The inference code here is our own. **That repo has no licence and its training data is for research only**, so the weights are fetched from it at setup, live in the git-ignored `sprite/penpal/hand/weights/`, and must never be committed or redistributed.

Tests: `cd sprite && .venv/bin/python -m pytest`. Those that need the weights skip without them.
