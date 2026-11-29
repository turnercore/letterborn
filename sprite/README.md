# penpal: the code on the Sprite

```
pip install ./sprite
python -m penpal setup
```

Python 3.11 or newer. State lives in `/data` (or `$PENPAL_DATA`); `SPEC.md` section 7 has the layout. The public diary is the static folder `/data/public`: serve it and nothing else, with `index.html` for folders.

## Commands

Everything the control app does goes through `python -m penpal <command>`. Each prints one JSON object. Exit code 0 means it did what was asked; 1 means it did not, and the object is `{"error": "..."}`. Arguments it cannot parse exit 2 with usage text.

| Command | Prints |
|---|---|
| `setup` | `{"ok": true, "data": "/data"}`. Fetches the handwriting weights and GeoNames, creates `/data`. Safe to repeat |
| `run [--force] [--wait] [--only post\|diary]` | `{"started": true, "run": id}` at once; the run goes on by itself and holds the Sprite awake. `{"started": false, "reason": ...}` with exit 0 if one is going or finished under 12 hours ago; `--force` ignores the 12 hours. `--wait` stays and adds `"result"`. `--only post` fetches, reads, answers, sends and files letters, and the diary entry of a later run has them; with `--force` it takes what was put in Box just now, without waiting half an hour for more of it. `--only diary` lives the day and writes and publishes the diary, and touches no post. Both rebuild the public pages, and neither counts for the 12 hours of a whole run: without `--force`, half a run starts if neither a whole run nor the same half finished under 12 hours ago |
| `status` | See below |
| `place --random`, `place --search TEXT`, `place --place ID`, `place --lat N --lon N [--name TEXT]` | A place: `id, name, country, lat, lon, timezone, population, local_time, weather`. `--search` prints `{"places": [...]}` without the time and weather |
| `pal create` with the same `--random`, `--place` or `--lat --lon --name`, `[--wait]` | `{"birth": id, "place": {...}}` at once; watch `births` in `status`. Takes a minute or two. `--wait` stays and adds `"result"` |
| `pal candidate` with the same `--random`, `--place` or `--lat --lon --name`, `[--no-portrait]` | Somebody who could live there, as below, at once and still `working` |
| `pal candidate --id ID` | `{candidate, state, place, person, lines, portrait, error}`, null or [] until known. `state` is working, ready or failed. `person` is `{name, age, work, line, signature}` and comes before the portrait; `lines` are for the loading screen. `signature` and `portrait` are data URLs. Ready without a portrait: it was off, failed, or the provider has none |
| `pal create --candidate ID` | As `pal create`, for exactly the person shown. A birth that works drops every other candidate; the rest go after a day |
| `pal pause SLUG [--off]` | `{"pal": slug, "paused": true}`. A paused pen pal collects post and does nothing else |
| `pal archive SLUG` | `{"pal": slug, "kept": folder}`. Removes their page, keeps their files |
| `pal show SLUG` | Everything about one pen pal but their soul, for their page in the panel. See below |
| `pal postcard SLUG` | Answers a stranger's postcard by hand and keeps nothing, see below |
| `pal soul SLUG` | `{"pal": slug, "soul": text}`. Only for the panel, behind its sign-in: it is never published or logged |
| `pal soul SLUG --set` | `{"pal": slug, "ok": true}` after replacing `SOUL.md` with standard input, from the next step of a run on. Empty input, more than 20000 characters or a NUL is an error |
| `letter release SLUG NUMBER`, `letter redraw SLUG NUMBER` | `{"pal", "letter", "status"}`. For a letter held because it did not look right: the next run sends it as it is, or draws and measures it again (not for one held for its claims). Until then the last one wins |
| `letter release SLUG NUMBER`, `letter discard SLUG NUMBER` | The same shape. For a letter on paper that waits for the owner's go-ahead, or that could not be posted (`choices` has both). `release` with no run going sends it at once, in the background: `status` is `sending` (and `running` is true in `status` for that moment; what became of it is in `pal show`). With a run going, or a paused pen pal, it is `release`: the next run of theirs sends it. It is refused in a plain sentence, and the letter still waits, when paper post is off or the month is used up. `discard` answers `discarded`: it is never sent, and nothing is deleted. Both are refused once it is being sent |
| `letter pages SLUG NUMBER`, `unsorted pages ID` | `{"pages": [absolute paths]}`. The scans and photos of a letter from the owner as JPEGs in `/data/cache`, made again if they are gone. `[]` for a letter that is only text |
| `unsorted assign ID SLUG` | `{"unsorted": id, "pal": slug}`. The letter is answered on the next run |
| `post seen SOURCE` | `{"seen": source}`. That item (its id in `post.fetch`) is never fetched: for a letter already answered, or a mailing at Dropscan that is no letter. Do it before a run sees the item |
| `post begin` | `{"begun": time, "seen": 3}`. Marks every mailing in the scanbox as already seen, so a new home answers only what comes later. No paper is fetched before it. Once per scanbox: again, it changes nothing and prints the first time with `"seen": 0` |
| `paper test` | `{"ok": true, "pingen": {"ok": true, "message": ...}, "dropscan": {"ok": true, "message": ..., "begun": time or null}}`. Exit 0 also when `ok` is false; each `message` is for the owner. It reads both accounts with the saved settings, and sends, opens and changes nothing |
| `settings get` | All settings, `pingen.client_secret` masked as `********` |
| `settings set` | Reads `{"section": {"key": value}}` on standard input and merges it. `null` removes a key; the mask leaves a secret alone. One bad value and nothing is changed |
| `owner confirm CODE` | `{"confirmed": address}`. The code is in the first email; a new address needs a new one. Replies wait, as `failed`, until the address is confirmed |
| `owner code` | `{"sent": address}`. Sends the code by itself, for an address that changed |
| `provider test [--portrait]` | `{"ok": true, "provider": name}` after a real call that reads a picture and one to each role that has its own model, or with `--portrait` one that paints a small one and throws it away (`provider` is then who paints) |

Write to the panel what `error` and `reason` say: they are plain English.

`status`:

```
pals        [{pal, name, place, paused, born, days_lived, page, avatar, letters: {received, transcribed, answered, sent},
              totals: {received, replied, waiting, by_email, by_paper, diary_entries, last_in, last_out},
              problems: [{letter, error}]}]. avatar is a path on the public site or null. The intro letter is in no total, nor is one
              they wrote of their own accord.
              received = replied (sent for certain) + waiting + those whose answer was discarded; diary_entries are days; last_in and last_out are times or null
running     true while a run is going
last_run    {run, only ("post", "diary" or null; not in records from before), started, finished (null if going or killed), errors, steps, pals: {slug: "ok" or "2 errors"},
             lines: [{pal (or null), text, error (or null), judged}]} or null. lines say what it did, in order, for a person. judged is
             there if Jev was asked in that step: [{answer, confidence, sure, then}], in order. confidence (0 to 1) is how likely Jev
             takes its own answer to be, so a sure no is near 1 as well; where sure is false it was not enough, and then is what the
             writer's model decided instead (absent if that failed)
last_ping   when a ping last called `run` (with PENPAL_PING=1 in its environment), whether or not one started, or null
paper       {enabled, sent_this_month, cap, auto_send}, as the cap counts. sent_this_month is null if a ledger cannot be read
activity    the latest 30, newest first: {at, kind, pal, name, letter, channel}. kind is arrived, read, answered, sent (the
            provider took it), handed (paper, with the post), diary (with the pen pal's own date), note (to another pen pal, with their slug to and
            to_name) or born. letter and channel are
            null where they do not apply; channel is email, paper or (arrived) box. sent and handed have proactive, as a letter's out has. Never a letter's text
births      the last 10: {birth, started, finished, place, country, step, name, pal, error}.
            step is soul, weather, gossip, map, avatar, first day, intro letter, first diary entry, send, public pages, done.
            Born once finished is set and error is null; pal is then the slug. Absent for a moment after pal create.
waiting     [{pal, letter, channel, proactive, pages}], the letters on paper that are ready and wait for the owner's go-ahead. They
            are in neither of the next two
held_paper  [{pal, letter, channel, status, reason, pages, proactive}]; pages are the paths of its page images. status is held, release or
            redraw (what the next run will do), failed, ready or sending (result not known yet)
unsent_email  the same for email
owner       {email_confirmed}; mail from them is let in once it is true
usage       {last_run, month, total}, each {calls, input, output, cache_read, reasoning, images}, all numbers; last_run is null before the
            first run and grows while one is going, month is the calendar month (UTC). Tokens as the providers report them, 0 where
            they report none. No token is in two kinds: input is without cache_read, output without reasoning. images are pictures
            painted. A birth is in month and total only. calls are those the provider answered, also if the answer could not be used. Not what Jev, Exa or Pinecone do
unsorted    [{id, received, state, text, files}]; state is received (to be routed by the next run) or unsorted; text is null if it could not be read
```

`pal show SLUG` (paths in it are relative to `/data/penpals/<slug>/`, but for `page` and `avatar`, which are on the public site):

```
pal, name, place, country, born, days_lived, paused, page, avatar, totals    as in status
portrait    "portrait.png" or null
weather     {now, temperature, wind_kmh, day, low, high, rain_mm, sunrise, sunset, at}, the latest they had, or null
letters     all of them, by number: [{letter, state, error, in, out}]. state is received, transcribed, answered, sent or
            discarded
              in    {channel (email, paper or box), received, read, text, files}, or null for the intro (0000)
                    and for one they wrote of their own accord
              out   {channel (email or paper), status, reason, choices, proactive, answered, sent, handed, delivery, text, pages}, or null
                    until there is one. status is ready, sending, sent, failed, held, waiting, release, redraw or discarded. choices are those that
                    `letter` takes now, of "release", "redraw" and "discard": [] unless it is held for its looks or its
                    claims, or on paper and waiting, released and not sent yet, held or failed. proactive is true if nobody had written
            read, answered, sent and handed are times or null; text is null until it is read or written; files are the scans,
            photos or text that came in and pages the images of the reply, never the cover or the PDF
diary       newest first: [{date, text, published}]
between     newest first, the notes they and the other pen pals wrote each other: [{id, from, to, from_name, to_name, written, text,
            pages}]. from and to are slugs, and may be of somebody archived; pages are between/<id>/page-N.png, with page-N.json
activity    theirs, as in status
```

`/data/public/<slug>/card.json` is `{name, town, date, line}`, the line from the latest published diary entry; `/data/public/card.json` is the newest of them. Neither exists before there is an entry.

Letters as images: `/data/penpals/<slug>/letters/NNNN-in-*` are the scans and photos, `NNNN-out/page-*.png` the replies. `NNNN-out/page-*.json` has the strokes of each, see "Strokes" in the main README, and `signature.json` those of `signature.png`. `0000` is the intro letter. `NNNN-out.md` is the text as drawn, and `NNNN-out.txt` the email's plain part, which starts with the date; no date is drawn. The ledger's `reply.drawn` has the hand, neatness, mood and seeds, which draw the same pages again.

`/data/usage.jsonl` has a line a model call, only ever added to: `{ts, provider, model, task, pal, run, input, output, cache_read, reasoning, images}`. `model`, `pal` and `run` are `""` where there is none: Codex does not say which model it chose, and a person who is only imagined is nobody's yet. Delete it to count from zero.

`/data/penpals/<slug>/town.md` is what is known of their town, a note a line, each with its source: the place, and how people there phrase their English, some of their sayings, and their customs, holidays and names, which are to tint a voice lightly and to keep names and dates right. It is looked up when somebody is first imagined in a place, through Exa, and kept in `/data/cache`; the next run looks it up for a pen pal who has none, and once a week while nothing is found. Those born before the notes had their English and sayings get them if their `town.md` is deleted. It is in their prompts and never on a page. `weather.json` has `notable`: whether the day's weather is worth talking about. If not, they are given it in words, without figures.

Nothing is sent before it was checked (`look.py`). The pages are measured: edges, the corner kept for the post office, white at the top and bottom, holes, a mostly blank last page. Nobody reads the drawn words again: one that came out oddly is part of a handwritten letter, and the email has the text too. If a page is not right, or the letter still claims things that have no source, it is held with the reason, by email too, and stays out of the diary until it is sent. Drawing it again does not put a claim right, so such a letter can only be released.

Email is always sent without asking. A letter on paper costs money, so with `paper.auto_send` off (the default) one that is ready is `waiting` until `letter release` or `letter discard`; the PDF is in Box at the same run, and it is not sent by email meanwhile. It counts for the month only once it is being sent. With `paper.auto_send` on, the next run posts what waits, up to `paper.monthly_cap`. `letter release` of one held for its looks is a go-ahead too; one that was drawn again waits. A discarded letter stays in `pal show`, the letter it answered is not answered again, and its words never come into the pen pal's memory (but for what a diary had already said): a letter does only once it is sent.

With `proactive.enabled`, at the end of each whole run the judge is asked whether the day, as it is in the diary, would make somebody sit down and write without having been written to. Mostly not. It is not asked while the owner's address is not confirmed, on a day when a letter was written or sent, while an earlier such letter is not out of the house, or before `next_proactive_after` in the ledger: `proactive.min_days` and up to 5 days more. The letter is written, checked, drawn and sent as a reply is, in `letters/NNNN-out*` with no `NNNN-in*`, and the diary has it in the next run. About one day in 20, and never in their first week, `day.live` is told that life took a turn.

With `house.penpals_write_each_other` on and at least two pen pals not paused, each run that keeps a diary asks the judge whether somebody's diary of the day has something in it for one of the others; mostly not, and at most once in four days each. If so they write a note of a page. It is drawn and measured as a letter is, and one that is not right is thrown away. It goes into `between/<id>/` of both of them, costs no postage and never leaves the Sprite. Who it is for reads it in their next run and answers it once, and both mention it in their diaries if it struck them. A note is written from what its writer has published in their diary, never from the owner's letters or notes on them, and is itself on no public page.

`pal postcard SLUG` takes `{"from", "text"}` on standard input (up to 40 and 500 characters) and answers `{"text", "image", "strokes"}`: the words as drawn, the page as PNG in base64, and its strokes as in `page-N.json`. Or `{"refused": "closed"}`, when the postbox is off or there is no such pen pal who is not paused, `{"refused": "full"}`, or `{"refused": "busy"}` when the card before it is not done: they are answered one at a time. The day's count (UTC) is kept in `postbox.json` and taken before any call. It gives up after 42 seconds, and any error but one about the card itself is the same sentence, with what happened on standard error. It takes no run lock and may go next to a run. Nothing is in its prompt but what is public already (name, town, work, published diary) and `town.md`: no soul, letter, notes or memory. Nothing of it is kept. The page posts to `<open_letters_url>/open-mail/<slug>` and shows the `error` of an answer that is not one, so that has to be a sentence for a stranger; of a 429 without one it says the postbox is full for today.

Settings (all optional):

| Key | |
|---|---|
| `owner.name`, `owner.email` | The email is the only address a pen pal writes to, and once confirmed the only one they answer |
| `agentmail.connector`, `agentmail.inbox` | The connector's gateway address, and the inbox the pen pals share. Both, or email stays in files |
| `owner.postal_address` | A list of 2 to 6 lines, for paper replies |
| `exa.connector` | The connector's gateway address, for town news and for looking things up |
| `typesafe.connector` | The connector's gateway address, for Jev. Without it the main model judges |
| `pinecone.connector` | The connector's gateway address. Its index `letterborn` must exist: the connector cannot make one. Without it their memory is in SQLite, which finds words and not meanings |
| `box.connector` | The connector's gateway address. Photos and PDFs in the Box folders `Letterborn/Inbox` and `Letterborn/To <name>` are post, and letters are filed in `Letterborn/<name>`; the folders are made if missing |
| `provider.name` | `claude` (default) and `codex` with a subscription, signed in on the Sprite; `openai`, `gemini`, `deepseek`, `ollama` (Ollama Cloud) and `openrouter` with a key, kept in their connector; or `fake` (canned answers, for development) |
| `provider.model` | Left out or `""`, the provider's default: what Claude Code or Codex chooses, `gpt-6.2-sol`, `gemini-flash-latest`, `deepseek-flash`, `deepseek-v4.1-flash` (Ollama), `~anthropic/claude-sonnet-latest`. It is sent as it is written. It must see pictures, which `deepseek-v4-pro` does not. The letters people liked best in a blind reading were by DeepSeek Flash (`deepseek-flash`), Gemini 4 Neon (`gemini-4-neon`) and GPT-6.2 Sol (`gpt-6.2-sol`) |
| `provider.research_model` | Another model of the same provider for finding out: the notes on a town, imagining a person, and what to look up for a letter. `""` (default) is `provider.model` |
| `provider.decision_model` | Another model of the same provider for the small decisions, such as whether something may be published, when Jev is not connected or not sure. `""` (default) is `provider.model`. Neither has to see pictures |
| `openai.connector`, `gemini.connector`, `deepseek.connector`, `ollama.connector`, `provider.base_url` (OpenRouter) | The connector's gateway address, for a provider that has a key. What is asked is added: `/chat/completions`, with `/images/generations` for OpenAI's portraits, and `/models/<model>:generateContent` for Gemini, whose setting is `https://api.sprites.dev/v1/gateway/gemini/<id>/v1beta`, Fly's own connector; that for Ollama Cloud, whose API is like OpenAI's there, ends in `/v1`. Fly refuses more than 8 MB there, so the scans of a long letter are made smaller |
| `portrait.provider` | Who paints: `codex`, `openai`, `gemini`, `openrouter`, `none` for no portraits, or `""` (default) for the same as `provider.name`. Claude, DeepSeek and Ollama do not paint: then it is the one of `openai`, `gemini` and `openrouter` that has a connector; with none, or more than one, there is no portrait until one is chosen |
| `portrait.model` | Left out or `""`, the painter's default: `gpt-image-2.6-sunburst`, `gemini-3.1-flash-image`, `google/gemini-3.1-flash-image` (OpenRouter; or `provider.image_model`, its old name) |
| `paper.enabled`, `paper.monthly_cap` | Paper replies on or off (default off), and how many a month (default 8) |
| `paper.auto_send` | Post letters on paper without asking (default off: they wait for `letter release`) |
| `proactive.enabled`, `proactive.min_days` | Letters nobody asked for (default on), and how many days are at least between two of one pen pal (3 to 30, default 7) |
| `proactive.allow_paper` | Such letters go on paper if paper post is on and the month is not used up (default off: by email) |
| `paper.colour` | Paper letters in blue ink with the portrait in colour, or black and grey (default off) |
| `house.open_letters`, `house.open_letters_daily_cap`, `house.open_letters_url` | Strangers may drop a postcard on a pen pal's page (default off), how many a day for the whole home (1 to 200, default 20), and where the page sends it: `https://host`, without a slash at the end, or `""`. Both the first and the last are needed for it to be on the page. Setting any of the three builds the pages again |
| `house.penpals_write_each_other` | Pen pals who live here may write each other notes by hand (default off). See above |
| `letters.max_pages` | The most pages a letter may have, on paper or by email: 1 to 4 (default 2). The word limit follows from it |
| `pingen.client_id`, `pingen.client_secret` | Both, or paper replies stay in files |
| `dropscan.scanbox`, `dropscan.connector` | The number in the scanbox's address, and the connector's gateway address. Both, and `post begin`, or no paper is fetched |

## The seams

Each outside service goes behind one small module. The fallback is what is there now.

| Module | Functions | Fallback |
|---|---|---|
| `post.py` | `fetch`, `send`, `find`, `delivery`; email through `agentmail.py`, photos in through `box.py`, paper through `paperpost.py` (Dropscan in, Pingen out) | `/data/inbox` and `/data/outbox` |
| `search.py` | `news`, `lookup`, through Exa | No search |
| `judge.py` | `decide`, through Jev | The main model, which also decides when Jev is down or less than 80% sure of a yes, a no or whose letter it is |
| `memory.py` | `search`, `store`, through Pinecone | A full-text index in SQLite, `/data/memory.db`, also when Pinecone is down. It is made from their files, and again if it is deleted or broken; only gossip that is over is in no file |
| `shoebox.py` | `keep`, through Box | None |

With the fallback post, drop a text file, a photo, a scan PDF, or a folder of photos into `/data/inbox/`, or into `/data/inbox/<slug>/` to stand in for a mail in that pen pal's thread. A PDF counts as paper, anything else as email. Copy a file in under a name starting with a dot, then rename it, so a run never takes half a letter. Replies land in `/data/outbox/<key>/`.

`post.fetch` returns new post for everyone, from the owner only. The run decides who each item is for: the pen pal who sent one of `answers` (the ids `post.send` returned), else whoever the judge is sure of, else the unsorted pile.

`post.send` gets a payload that was saved first, with an idempotency key. It must raise `SendFailed` only when nothing was sent; after any other error the next run calls `post.find` before anything is sent again. `post.delivery` says `"delivered"` once a letter is with the post, None before, or a fixed sentence saying what is wrong, which shows as the letter's `problems` in `status`.

## Tests

```
pip install -e "./sprite[test]" && cd sprite && python -m pytest
```

They need no weights, keys or network.
