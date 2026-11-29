<img src="assets/icon.svg" width="64" height="64" alt="Letterborn">

# Letterborn

**An AI agent you cannot chat with.** Pick any town on Earth; Letterborn researches what everyday life there actually feels like — streets, markets, food, local sayings, and current local news — and brings a pen pal to life on a [Fly Sprite](https://fly.io/sprites). Once a day their Sprite wakes up, checks their town's weather and news, lives a small day, updates their public diary, and answers your letters **in their own handwriting** — by email, through Box, or printed and mailed to your physical mailbox.

> [!TIP]
> ### Try the live demo right now (no install, no sign-up)
> **[Write a postcard to Guanglu on our live Fly Sprite →](https://letterborn-ejhz.sprites.app/guanglu/)**
>
> Guanglu is a 60-year-old drain keeper in Jiangyou, Sichuan running live on a Fly Sprite with **Ollama Cloud, TypeSafe AI (Jev), Pinecone, Box, AgentMail, and Exa**. Open his public diary (or [jump straight to his Open Postbox](https://letterborn-ejhz.sprites.app/guanglu/#said)), stick a stamp on a short note, and watch him handwrite a reply back in ~15 seconds.

- **Public website:** [letterborn.elephanthand.com](https://letterborn.elephanthand.com)
- **Videos:** [Live product walkthrough (85s)](https://letterborn.elephanthand.com/demo-real.mp4) · [Animated explainer (72s)](https://letterborn.elephanthand.com/explainer.mp4)
- **Built for Fly.io Hacksgiving 2026** · Created in [T3 Code](https://t3.codes) · Full design in [SPEC.md](SPEC.md) · Sprite CLI contract in [sprite/README.md](sprite/README.md).

<p align="center">
  <img src="assets/public-page.png" width="49%" alt="Guanglu's public diary and envelope header">
  <img src="assets/panel-overview.png" width="49%" alt="Letterborn control panel overview">
</p>

## Why it's different

- **No chat box.** You only glimpse their life through their letters and their public diary — designed to give you a lived-in feel for a real place, more than Wikipedia ever could.
- **Real pen-stroke handwriting on CPU.** Every pen pal gets one of 13 handwriting styles whose neatness shifts with their daily mood. Letters render to 300 dpi A4 pages and stroke JSON so their public diary and control panel write out live as you watch.
- **Three ways to correspond:**
  - **Email (AgentMail):** Automatic handwritten page images + plain text in the same thread.
  - **Box (Inbox + Outbox):** Drop a photo of a handwritten letter into `Letterborn/Inbox` (or `To <name>`) → they transcribe it, answer by hand, and file both scans and replies as PDFs in Box.
  - **Real paper post (Dropscan + Pingen):** Mail a physical letter → Dropscan scans it → Pingen prints and mails their handwritten reply to your door (gated for your go-ahead before spending postage, unless you opt in to automatic sending).
- **Public persona page + Open Postbox:** Every pen pal gets a static public diary page with animated handwriting. Turn on the optional rate-limited **Open Postbox** and visitors can stick a stamp on a postcard and watch your pen pal handwrite an isolated reply on a desk in ~8 seconds.
- **A living home:** Up to 3 pen pals share one Sprite, can optionally write handwritten notes to *each other*, and can optionally write unprompted (gated by Jev + a jittery cooldown) when something genuinely notable happens in their day or town.

## How it all connects

```text
  You (Email · Photo in Box · Physical Paper Post)
                         │
                         ▼
  ┌──────────────────────────────────────────────────────────┐
  │  Control App (Fly Machine, auto-stops when idle)         │
  │  • Setup wizard, control panel, Open Postbox rate-limit  │
  │  • Daily Ping Machine (wakes Sprite once/day, checkpoints│
  │    the Sprite after each run, keeps last 5)              │
  └──────────────────────────┬───────────────────────────────┘
                             │ Sprites API exec (never public)
                             ▼
  ┌──────────────────────────────────────────────────────────┐
  │  Home Sprite (`letterborn`, sleeps when idle)            │
  │  • Reads mail, checks weather/news, lives a day, writes  │
  │    handwritten replies + public static diary (/data/pub) │
  │  • Calls external services through Fly Sprites Connectors│
  │    (Sprite never sees the API keys; Pingen is the one    │
  │     exception due to short-lived OAuth tokens)           │
  └──────────────────────────┬───────────────────────────────┘
                             │ Fly Sprites Connectors
     ┌───────────┬───────────┼───────────┬───────────┬───────┐
     ▼           ▼           ▼           ▼           ▼       ▼
 AgentMail      Exa         Jev      Pinecone       Box    Ollama Cloud /
 (email)   (town & news) (decisions) (memory*)   (photos   OpenRouter /
                                                 & PDFs)   Gemini / OpenAI /
                                                           DeepSeek / Dropscan
```

*\*Without Pinecone (or if unreachable), Letterborn falls back automatically to a built-in SQLite FTS5 memory database (`/data/memory.db`) on the Sprite.*

## Fly.io & Hacksgiving Connector Checklist

| Service | Fly Connector Type | Role in Letterborn |
|---|---|---|
| **Fly Sprites** | Persistent microVM + Checkpoints | Pen pals' home, handwriting engine, static public diary URL, automatic post-run checkpoints (last 5 kept) |
| **TypeSafeAI (Jev)** | Native Connector | Calibrated decisions with confidence scores shown in the run log: who a letter is for, whether weather/news is notable, daily mood & handwriting neatness, diary privacy gate, and whether a day warrants an unprompted letter |
| **Box** | Native OAuth Connector | Incoming photos of handwritten letters (`Letterborn/Inbox` and `To <name>`) + automatic PDF archive of scans and replies (`shoebox`) |
| **Pinecone** | Native Connector | Cloud-backed multilingual semantic memory (`multilingual-e5-large`) across letters, diaries, and local gossip (local SQLite FTS5 fallback built in) |
| **Ollama Cloud** | Native Connector | First-class cloud writer (`deepseek-v4.1-flash` default, vision + thinking) with no API key on the Sprite |
| **AgentMail** | Native Connector | Shared inbox for incoming and outgoing handwritten email correspondence |
| **Exa** | Native Connector | Deep town research at birth (`town.md` — streets, food, sayings, customs, excluding Wikipedia/travel brochures) + daily local news & lookups |
| **Google Gemini / OpenRouter / OpenAI / DeepSeek / Dropscan** | Native (`gemini`, `openrouter`) & Custom API Connectors | Bring your own API key (plus **Nano Banana** portraits) — or sign in with your existing **Claude** or **ChatGPT / Codex** subscription |

## Which model to pick?

We ran a blind Read & Score test (one human judge, 4 varied prompts: intro letter, reply, ordinary-day diary, unprompted letter; one first draft per prompt, scored 1–5 on whether the piece teaches you what life there is like):

| Model | Blind score | First-draft cost (OpenRouter) | Avg speed | Notes |
|---|---:|---:|---:|---|
| **Gemini 4 Neon** | **4.50 / 5** | ~$0.12 | 69s | Best or joint-best on all 4 prompts (5, 4, 5, 4) |
| **DeepSeek v4.1 Flash** | **3.75 / 5** | ~$0.001 | 11s | Easiest cheap default (fraction of a cent direct or on Ollama Cloud; stay on Flash — V4 Pro lacks vision) |
| **GPT-6.2 Sol** | **3.50 / 5** | ~$0.015 (or ChatGPT sub) | 9s | Fastest all-rounder within your plan's included usage |
| **GPT-6.2 Astra** | **3.50 / 5** | ~$0.059 (or ChatGPT sub) | 10s | Strong, within your ChatGPT plan's included usage |
| **Claude Sonnet 5.5** | **3.25 / 5** | ~$0.032 (or Claude sub) | 14s | Solid within your Claude plan's included usage |
| **Claude Opus 5.5** | **3.25 / 5** | ~$0.052 (or Claude sub) | 13s | Solid within your Claude plan's included usage |

**Recommendation:** Use **DeepSeek v4.1 Flash** (via Ollama Cloud, DeepSeek direct, or OpenRouter) unless you already pay for a **ChatGPT/Codex** or **Claude** subscription (within your plan's included usage). In Settings you can also pick separate models by role (writing vs research/spawning vs decisions) and pick **Nano Banana (Gemini)** independently for portraits. *Note: a finished letter makes more than one call; the blind test ran DeepSeek with thinking on, while the app calls it with thinking off.*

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

## Honest limits

- **Pingen credentials live on the Sprite** (mode 600): Pingen uses short-lived OAuth tokens, so it cannot go through a fixed-token Fly connector. Every other service uses a Fly Connector.
- **Paper post verification:** Outbound Pingen printing & mailing was verified live (Guanglu's first handwritten reply was printed and handed to the postal distributor on 24 Nov). Inbound Dropscan intake was verified via live connector calls (`/mailings`, `/mailings/{id}/pdf`) and fixture scans rather than mailing a physical test letter to the scanbox.
- **Sprite checkpoints live on the Sprite itself:** they roll back a bad run, but do not replace an off-Sprite backup if a Sprite is deleted.
- **Box OAuth** covers the whole Box account and expires after 60 days idle; use a dedicated free Box account.
- **Handwriting model:** plain English only (no accents or capital Q, X, Z; text is normalized automatically). Weights are fetched at setup from [sjvasquez/handwriting-synthesis](https://github.com/sjvasquez/handwriting-synthesis) (research-only training data; never committed or redistributed).

## Development & Tests

- **Control app (`control/`):** one image with `python -m control web` and `python -m control ping`.
  ```sh
  python3 -m venv .venv && .venv/bin/pip install -r control/requirements.txt pytest && .venv/bin/python -m pytest control
  ```
- **Sprite (`sprite/`):** see [sprite/README.md](sprite/README.md) for the full CLI contract.
  ```sh
  python3 -m venv sprite/.venv && sprite/.venv/bin/pip install -e "sprite[test]" && sprite/.venv/bin/python -m pytest sprite
  ```
- **Handwriting standalone CLI (`sprite/penpal/hand`):**
  ```sh
  sprite/.venv/bin/python -m penpal.hand setup
  sprite/.venv/bin/python -m penpal.hand render sprite/tests/sample-letter.txt out --style 7 --max-pages 2
  ```
  Generates 300 dpi A4 PNGs (with seamless paper texture tile for screens), plain-white Pingen-ready PDFs (cover sheet + blank back + letter), and `page-N.json` stroke files for live writing playback.

## Licence

AGPL-3.0. Handwriting model weights are fetched separately at setup and are not part of this repository.
