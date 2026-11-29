# Letterborn: product spec

Fly.io Hacksgiving entry, 23 to 29 November 2026. Product decisions were made by Turner in a grilling session on 23 Nov and are logged at the end. Facts marked **[verified]** were read on the provider's own page on 23 Nov. Anything not yet proven is listed under "To verify first".

## 1. Pitch

Get a pen pal who lives somewhere real. Pick a spot on the map and a person is born there: a name, a hidden soul, their own handwriting. Once a day they live a small day shaped by their town's real news and weather, reread their diary, and answer your letters by hand, by email or on paper through the actual post. You only glimpse their life through their letters and their public diary. It is a personal agent on a Fly Sprite whose whole interface is the postal service.

## 2. Contest rules [verified, fly.io/hacksgiving]

- An agent that runs on a Sprite and uses at least one Sprites connector.
- Built during Hacksgiving week (Mon 23 to Sun 29 Nov).
- Submit a link to the code, a demo and a short description through the form before midnight PST on Sun 29 Nov. One entry.
- Share it on X, Bluesky, LinkedIn or Reddit with a short demo, tagging @flydotio. A video is optional.
- Prizes: grand, second place, and "Weird Uncle" for the strangest agent. Winners announced Tue 1 Dec.

## 3. What we build

1. **The Sprite**: home of up to 3 pen pals. Holds their files, the daily run, the handwriting model and the public diary pages.
2. **The control app**: one small Fly app with the setup wizard, the control panel and the daily ping.
3. **letterborn.elephanthand.com**: the public site, in a second repo (`letterborn-site`, on Forgejo only), with "Host your own" and a hosted-version waitlist.

One install serves one owner. There are no user accounts and we never hold other people's keys. A hosted service is out of scope apart from the waitlist. The language and framework are open, as long as it runs on Fly.

Repos live on GitHub (`turnercore`), mirrored to Forgejo, and go public under **AGPL-3.0** before submission.

## 4. Architecture

| Part | Runs on | Does |
|---|---|---|
| Pen pals | One Sprite, a folder per pen pal | The daily run, generation, handwriting, all mail and model calls |
| Diary pages | The Sprite's public URL, `/<pen-pal>` | Read-only public page per pen pal |
| Control panel and wizard | Control app, web Machine, `<app>.fly.dev`, stopped when idle | Setup, settings, add or archive pen pals, status. Fly's proxy starts it on a visit |
| Daily ping | Control app, second Machine, same image, `--schedule daily` | Once a day starts the run on the Sprite through the Sprites API, waits for it, makes a checkpoint and exits |
| Public site | superzima, behind Caddy | Install instructions and the waitlist |

**The control app is stateless.** It has no volume. Every setting lives on the Sprite, which is the persistent disk. The app holds two Fly secrets, `ADMIN_PASSWORD` and `SPRITES_TOKEN`, and uses the Sprites API (`https://api.sprites.dev`, bearer token) to create and manage the Sprite and its connectors. Because nothing depends on a volume, the ping Machine reaches the Sprite itself and never needs to wake the web Machine. The Sprite is always named `letterborn`, so both Machines find it with no stored state. The wizard never takes over a Sprite of that name that this app did not make. Before setup, a ping that finds no Sprite does nothing.

**The Sprite's URL is public**, because of the diary pages, and URL auth is all-or-nothing [verified]. So the URL serves only read-only diary pages, from one HTTP service. Everything that acts (setup, settings, the daily run) goes through the Sprites API's exec with the Sprites token, never through the public URL.

**Post is handled in batches.** A letter arriving never starts a run. Everything waits for the next daily ping, or for "run now" in the panel.

Facts the design relies on [verified, docs.fly.io/sprites]:

- A Sprite has 8 vCPUs, 100 GB of disk, pauses about 30 s after activity stops, and wakes on an HTTP request in 0.1 to 2 s.
- A Sprite service restarts on boot and receives the URL's traffic. The Tasks API (`/.sprite/api.sock`) holds a Sprite awake, at most 1 hour per task, refreshable.
- Sprites tokens come from sprites.dev/account. They are not Fly API tokens.
- A scheduled Machine "will only run according to the schedule", on a fuzzy daily cycle, and cannot be declared in `fly.toml`. Per review, still to prove: the cycle starts when the Machine first starts, app secrets reach every Machine in the app, and `fly deploy` does not update the ping Machine, so the update command must update its image too.
- Free plan: $5 of usage a month, up to 3 Machines and 3 Sprites, card required.

### Connectors

Connectors are the secret store. A connector keeps a credential in the Fly org and the Sprite calls `https://api.sprites.dev/v1/gateway/<provider>/<id>/<path>` with no key. Access is deny-by-default and granted by Sprite name prefix. The Sprites API can create a connector from a pasted key, so the wizard does this in a form. It first checks that the token may create and grant each connector; creating a Custom API connector needs a full-access token.

| Service | Via | Needed? | Used for |
|---|---|---|---|
| A model | OpenRouter connector (own key), or a sign-in on the Sprite | Yes | Thinking, writing, reading handwriting, portraits where it can |
| AgentMail | Connector | Yes | One inbox shared by all the pen pals: email in, email out. Polling only |
| Exa | Connector (`/search`, `/contents` only) | Yes | Local news, and looking things up before a reply |
| Open-Meteo | Direct HTTPS, no key | Yes | Weather |
| TypeSafeAI (Jev) | Connector (`/v1/systemone` only) | Optional | Yes/no, choice and score decisions: see "Jev" |
| Pinecone | Connector | Optional | Long-term memory: see "Memory" |
| Box | Connector | Optional | The shoebox: an archive of scans and sent letters, and photos of handwritten letters in |
| Dropscan | Custom API connector (fixed token), if Dropscan grants API access | For paper | Scans of paper letters |
| Pingen | Direct HTTPS, client credentials | For paper | Prints and posts paper replies. Tokens are short-lived, so a connector's single fixed token doesn't fit |

A model, AgentMail and Exa are required. Jev, Pinecone and Box are optional extras: an install without them still works, as described in their sections.

Only the Pingen client id and secret and the owner's email and postal address sit on the Sprite, in `/data/config/`, mode 600, outside every pen pal's folder.

## 5. Install

As friendly as is reasonable in a week.

- **Must ship: one pasted command.** It installs the Fly CLI if missing, signs in, asks for an app name, an admin password and a Sprites token, deploys the control app (one web Machine, `--ha=false` so there is no spare), creates the ping Machine, and prints the wizard's address. Run again, it updates both Machines.
- The README carries a "Deploy to Fly.io" badge that links to these instructions. Fly has no real deploy button: the badge is only a link.
- **If time allows: from the Fly dashboard.** Launch the public GitHub repo from the dashboard and set the two secrets there. The panel then shows the one command that adds the ping Machine.

## 6. Wizard and control panel

English only. Everything sits behind `ADMIN_PASSWORD`.

The interface starts from shadcn/ui components (React and Tailwind, built when the image is built) with our own styling, and our own components where shadcn has none or ours is better, such as the loading screen. The Flask server keeps the login and the Sprites calls and serves the built files. The public diary pages stay plain static HTML.

Wizard, in order:

1. **Welcome.** What you need and what it costs. Email-only can fit inside the free allowances; real post is about €15.
2. **Their home.** One button creates the Sprite, installs the code and the handwriting model, starts the service and makes the URL public.
3. **A mind.** Pick a model provider and sign in (see "Model providers"). A test call confirms it.
4. **Connectors.** Paste keys for AgentMail and Exa, each with a link to where the key comes from. The AgentMail key is made inside the one inbox the owner created, and the wizard reads the inbox address from the key. The wizard creates each connector, grants it to the Sprite and runs a test call from inside the Sprite. An "extras" section offers Jev, Pinecone and Box the same way; each can be skipped and added later from the panel.
5. **Your address, and paper post if you want it.** Your email address is required: the intro letter and the code go there. Paper post is optional and needs two accounts of your own: one that receives and scans your post, and one that prints and posts a PDF. This version supports Dropscan (scanbox number and token) and Pingen (credentials, and your postal address). The wizard checks both sets of credentials and shows the address block to write on envelopes.
6. **A pen pal is born.** A map: click anywhere, search a town, or Randomise (a real town of 5,000 to 300,000 people from GeoNames, weighted away from capitals). Shows the town, local time and tonight's weather, then one person who could live there: name, age, what they do, a sentence about them, their portrait (if the provider can paint one) with their signature in its bottom corner, and nothing of their soul. **Reroll** makes someone else in the same town; **Pick** brings that person to life, with progress while the Sprite generates the rest. Each person, the first and every reroll, takes a model call and an image, so a themed loading screen plays meanwhile: a spinner with changing lines such as "Finding a place to live…", "Living a life…", "Getting divorced…", "Picking a wardrobe…". It opens with 5 to 10 fixed lines while the person is invented. Once their text is ready, which is well before the portrait, the rest are playful lines about this person (their job, town, habits), written in the same model call. They are kind and give away nothing from the soul that the card doesn't. A "Paint a portrait" switch, on by default, has a tooltip saying that generation is faster without one; off, the signature stands in. Nothing is sent, published or kept until someone is picked. Before the pen pal is born it says plainly that their diary is public and may quote your letters.
7. **Their first letter.** The intro letter, in their hand, is shown and emailed to you. If paper post is set up, a checkbox also posts it to you on paper. The email carries a code, outside the letter itself; entering it in the wizard confirms your address as the only one they answer. The code is never in the letter, because the letter is shown on the public diary page.

Control panel, after setup:

- It opens on an overview of what is happening inside. Per pen pal: letters received, replied to and still waiting, the intro letter not counted; replies by email and on paper; days lived; diary entries; last letter in and last reply out. For the house: what the last run did, step by step in plain words, when the next one is, paper replies this month against the cap, and what needs the owner. Below it, recent activity, newest first: a letter arrived, was read, answered, sent or handed to the post, a diary day was written. It comes from the ledger and run records already on the Sprite and shows nothing of a soul.
- Up to 3 pen pals, each with status, last run, the letters both ways as page images, a link to the diary page, pause and archive.
- Add a pen pal (step 6 again). Archiving keeps the files, removes the diary page and frees the slot. No two pen pals share a first name, archived ones included, because letters find them by name.
- The unsorted pile: letters, paper or email, that named no pen pal, to assign by hand. An assigned letter is answered on the next run.
- Paper replies held back or failed, with the reason.
- Last ping, "run now", and settings for the provider, connectors, the most pages per reply, and paper post (including the monthly paper cap and printing in colour, off by default).

## 7. A pen pal

**Anyone, at random.** Gender, age, work and temperament are rolled from the place and random seeds. The wording everywhere is "they" or "your pen pal".

Born at creation:

- `SOUL.md` from the place, its real character and the seeds. Hidden by default; can be viewed or edited in the authenticated control panel behind two warning confirmations (decision 47).
- A hand: one of 13 styles, and neatness from temperament.
- A first diary entry using tonight's real weather, and a first gossip list.
- A portrait, if the chosen provider can make images, painted from everything setup knows (name, age, work, town, soul), with their signature in the bottom corner. On the diary page the signature runs off the picture onto the page. Without a portrait, the signature is the avatar.
- An intro letter: why they want a pen pal, made by the same pipeline as a normal reply, so setup tests the whole renderer.

They write in plain English whatever their town, because the handwriting model has no accents and no capital Q, X or Z. Names are generated to fit.

Pen pals can optionally write unprompted when something genuinely notable happens in their day or town, gated by Jev and a jittery cooldown (decision 55; email by default, paper opt-in with go-ahead gate). Up to three pen pals on one Sprite can also optionally exchange handwritten notes with each other (decision 51).

### Files

```
/data/penpals/<slug>/
  SOUL.md            hidden personality, written once
  setup.json         place, coordinates, timezone, hand, caps
  portrait.png       optional
  gossip.md          what they've heard lately, each item with expiry and source link
  notes.md           promises, questions to ask, open threads, "my week" (about 60 lines)
  correspondent.md   facts the owner stated, each citing its letter number
  diary/<date>.md    one public entry per run, dated by their local date
  diary/summary.md   running summary once the diary passes about 30 entries
  letters/NNNN-in.md   transcription, plus the raw scan or photos
  letters/NNNN-out.md  the exact text rendered, plus the PDF and page images
  ledger.json        every item in and out: its state and the provider's ids
  log/<run-id>.json  steps, timings, errors
/data/config/        owner's email and postal address, Pingen credentials. Mode 600
/data/public/        built pages, from an allow-list
/data/unsorted/      paper letters that named nobody
```

## 8. The daily run

One ping a day runs every pen pal, at whatever hour the ping Machine was created. Roughly daily is fine; they don't need to write in their own evening.

On each ping:

1. **Guard.** A run starts only through the Sprites API. A lock stops two runs overlapping. Skip if a run finished under 12 hours ago, unless forced by "run now". Hold the Sprite awake until done.
2. **Fetch the post.** New Dropscan mailings are routed to a pen pal (see "In by post"). The shared inbox is polled and routed the same way (see "In and out by email"). Every item is saved under `letters/` and recorded in the ledger with a state (received, transcribed, answered, sent), so nothing is handled twice and a step that failed is picked up by the next run. A mailing Dropscan hasn't finished scanning is looked at again next run.

Then, for each pen pal that isn't paused:

3. **Their day.** Fetch weather for their coordinates and local news from the last 3 days, in the local language too. Jev goes through each item and decides whether this person would have heard about it or cared. What survives updates `gossip.md` (at most 5 new items, each with expiry and source link; expired ones dropped). Jev also picks tonight's mood and how neat their handwriting is today, so the hand changes with the day. The model then writes a brief account of what happened to them today, consistent with their soul, the weather, the mood, their notes and recent diary.
4. **Remember.** Load `SOUL.md`, the last 7 diary entries plus the summary, `notes.md`, `correspondent.md`, `gossip.md` and today's account.
5. **Read the letters.** Scans and photos are transcribed exactly: spelling and line breaks kept, unreadable words marked `[?]`, nothing summarised or answered.
6. **Answer each letter.** The two oldest unanswered letters on disk, oldest first. Before writing they may look things up (Exa), search their memory and reread their own files. The reply is a letter: greeting, body, sign-off. It carries no handwritten date: paper arrives days later, and the handwriting model draws numbers badly. The date stays in the ledger, the email's plain text and the panel. It answers what was asked, tells one small thing from their own week and one real thing from town, and asks one question. A check then looks for claims about the real world that have no source and claims about the owner that aren't in the owner's letters; if it finds any, the letter is rewritten once without them.
7. **Write it by hand** (see "Handwriting"), then check the finished letter before anything is sent, by email or paper. An automatic layout check measures the blank space (top, bottom, between paragraphs), margins, reserved zones, overflow and page count (decision 59: no model vision readback; a few quirky handwritten letters are part of the charm and the plain text is always kept). A failing layout is held for the owner, who sees the reason and the page.
8. **Send it in kind.** A paper letter gets a paper reply if paper post is set up; otherwise, and for email, the reply goes by email. The exact payload and an idempotency key are saved before sending, and the provider's id after. A letter is marked sent only once the provider confirms it. If the result is unknown, the next run asks the provider what happened instead of sending again. A paper reply that fails stays queued for paper and shows in the panel; it does not fall back to email.
9. **Diary and notes.** After all letters, they write a diary entry of about 200 words: their day, one real thing from town, and anything they read or wrote that struck them. **Feelings and facts**: the entry may quote the owner's letter and repeat what they said, the way a real diary would. The one limit is nothing sensitive: no secrets, passwords, account numbers, addresses or phone numbers. Jev checks the entry for those; a failing entry is rewritten once, and if it still fails, or the check cannot run, it is saved but not published. A second run on the same local date adds to that day's entry. `notes.md` and `correspondent.md` are updated with promises, questions, open threads and facts the owner stated. Never a guess.
10. **Wrap up.** Store the day's letters, diary entry and gossip in memory, file scans and reply PDFs in the shoebox, rebuild the public pages, write the log, and check the delivery status of earlier paper replies.

A run with no post still does steps 3, 4, 9 and 10, so their life carries on between letters. One pen pal's failure is logged and does not stop the others.

### Jev

Jev (TypeSafeAI's decision model) answers typed questions with probabilities. It is the pen pal's filter and judge, not their voice:

- Would this person have heard of, or cared about, this news item?
- What mood are they in tonight, given the weather, the day and their recent diary?
- How neat is their handwriting today?
- Which pen pal is this letter for, paper or email, or none? It gets the letter's text (for email, the subject too) and, for each pen pal, their name, town, what they do and their last letters both ways. So a letter with no greeting, or a name misread from handwriting, can still be placed by what it talks about.
- Does this reply claim something unsourced?
- Does this diary entry contain something sensitive (a secret, password, account number, address or phone number)?

Without the Jev connector, or when Jev is unsure, the main model is asked the same questions.

### Memory

With the Pinecone connector, every letter both ways, every diary entry and every gossip item is stored, per pen pal. Before replying, a pen pal searches it for what the owner said before, so they can bring up something from weeks ago. Without Pinecone (or when Pinecone is unreachable), they use a built-in SQLite FTS5 database (`/data/memory.db`) alongside `notes.md`, `correspondent.md`, and the diary summary (decision 58).

### The shoebox

With the Box connector, each scan of the owner's letter and every letter a pen pal sends, on paper or by email, is filed as a PDF in a Box folder per pen pal, inside one folder called "Letterborn" that we use if it is there and make if not. We never read or change anything outside it. The folder is private; the owner may share it, but a paper letter's PDF has the owner's address on its cover. A letter is filed when it is sent; one Box did not take is tried again the next day. Nothing in the archive is read back, replaced or deleted by us: the owner deletes in Box.

Box is also how photos of handwritten letters come in (decisions 46 and 48), because the AgentMail connector refuses attachment downloads (checked 24 Nov). The owner puts photos (JPEG or PNG) or a PDF in "Letterborn/Inbox", with Box's phone app for example; we make the folder. Each PDF is a letter, the loose pictures together are one letter with its pages in upload order, and a subfolder is one letter. There is also a folder "To <name>" for each living pen pal, read the same way; a letter there is theirs without asking the judge. The daily run transcribes a letter like a scan, and for one in the Inbox the judge decides who it is for, as with email; if unsure it goes to the unsorted pile. A letter whose newest file is under 30 minutes old waits for the next run, and each file is read once. One that cannot be read, or has more than 20 pages or 50 MB, stays, and the panel names it. Files in "Letterborn" itself are not post. Anyone the owner lets into the folder can write to the pen pals.

## 9. Model providers

Every thinking step goes through one interface with a backend per provider. The run itself is a fixed script, so sending mail, paying for paper and publishing never depend on a model improvising.

| Provider | How the owner connects | Notes |
|---|---|---|
| Claude | The owner opens the Sprite's console and signs in to Claude Code there with their Claude subscription | Claude Code is preinstalled on every Sprite. Cannot make portraits |
| Codex | The wizard starts `codex login --device-auth` on the Sprite and shows OpenAI's link and code; the owner enters the code at OpenAI | Codex is preinstalled |
| OpenRouter | Paste a key, held by the connector | No subscription needed |

The providers' terms set these flows [verified, 23 Nov]:

- **Claude.** Anthropic does not let a third-party app offer Claude.ai login or handle its credentials: "sign-in to a Claude account must complete through Anthropic's own flow". An end user signing in to the unmodified Claude Code on a hosting platform is allowed. So the wizard never relays a Claude sign-in. It gives the one command that opens the Sprite's console, the owner signs in there, and the wizard tests it.
- **Codex.** The device flow completes on OpenAI's own page; the wizard only displays the link and code.
- **Antigravity is not offered.** Google's terms forbid reaching Antigravity through third-party software and do not support wrapping `agy` in an application on consumer plans; accounts can be suspended.

Each owner uses their own subscription or key. We never pay for or pass on model usage.

The agent reads handwriting itself: scans are turned into page images on the Sprite and handed to the model.

## 10. Handwriting

A neural handwriting model on the Sprite's CPU draws every letter as pen strokes, different every time. We write our own CPU inference this week for the open-source `sjvasquez/handwriting-synthesis` model (13 styles, a neatness bias from 0.6 loose to 0.95 tidy).

- **The upstream repo has no licence and its training data is research-only.** The weights are fetched from upstream at install time and never committed to our repo. This is acceptable for the contest and must be resolved before any paid hosted service.
- Text is normalised to the model's alphabet and wrapped at about 45 characters a line. Lines are drawn in parallel across the 8 vCPUs, once each.
- Pages are A4 at 300 dpi with a larger signature line. The control panel sets the most pages a reply may have, paper or email: 1 to 4, default 2 (`letters.max_pages`). The word limit follows from it. Paper is printed double-sided, behind a standard cover sheet (see section 11) that does not count as a page. The letter's own pages have no address and no reserved area but Pingen's edges and bottom-left corner, and the writing runs full width from the top; no page is left mostly blank.

## 11. Mail flows

### Paper post: bring your own accounts

Paper needs two services, each on the owner's own account: one that receives and scans post, one that prints and posts a PDF. This version has Dropscan and Pingen, both European. Others can be added behind the same two seams.

### In by post: Dropscan

A scanbox in the owner's own name, used only for pen pal letters. Dropscan accepts mail only for names on the account [verified], so envelopes carry the owner's name:

```
Turner Monroe
Scanbox #NNNNN
Ehrenbergstr. 16a
10245 Berlin
Germany
```

- The workflow for originals is "open, scan, destroy". Nothing is forwarded.
- Each run lists new mailings, downloads the PDF and asks Jev which pen pal it is for (see "Jev"). A pick Jev is not sure of goes to the unsorted pile. A `c/o Margriet` line is added to the block only if a test letter proves Dropscan delivers it.
- API access is by request and may not come with every plan. Turner's token works (checked 23 Nov). For an owner without it, the panel takes an uploaded scan PDF.
- A scanbox knows who a letter is for, not who sent it, so anyone with the address could set off a paid reply. Paper replies have a monthly cap (default 8); past it they are held and shown in the panel.
- Paper replies give the same block as the return address.
- Setup marks every mailing already in the scanbox as handled, so old post and Dropscan's own sample documents are never answered.
- The wizard prefers a Dropscan token limited to `scans:read` but accepts a wider one (our own install uses one; Turner could not find how to make a second). A connector can limit paths but not methods, so with a wider token the wizard warns that the Sprite could forward or destroy post. Our code never does either.
- Post is taken Monday to Friday. Prices are Dropscan's own and change; the wizard links to their price list instead of quoting it.

### In and out by email: AgentMail

- All pen pals share one inbox, on a key limited to that inbox. Each signs their own letters, and the subject line carries their name, for example "Guanglu: a letter from Jiangyou".
- Incoming mail goes to the pen pal whose email thread it answers. Anything else is sorted by Jev, the same way as paper.
- They answer only mail from the owner's confirmed address that also passed the sender checks (SPF, DKIM, DMARC), since a `From` line alone can be forged. Everything else is left unread.
- Typed emails are saved as they are. A mail with an attached photo stays unread, and the panel says to put the photo in Box.
- Replies wait until the owner's address is confirmed, so a mistyped new address never gets one. The code can be sent again by itself.
- Mail that says it was sent by a machine (an out-of-office note) is not answered.
- Replies: each page inline as an image, the whole letter attached as a PDF, and a plain-text part with the same words for screen readers. A request may carry at most 6 MB of inline content, so page images are compressed to fit and a full 3-page letter is part of the tests.

### Out on paper: Pingen

- Fetch a token per run, upload the PDF, create the letter with the address on the left, auto-send, black and white, standard post.
- The letter goes to the owner's stored postal address. The return address is the Dropscan block.
- Every paper reply has a standard cover sheet, laid out from Pingen's official layout guide, not from numbers copied here: the owner's address typed where the envelope's window shows it and, below the window area, who it is from: the pen pal's name, their signed portrait (if there is one), the town and country they write from, and the name "Letterborn" in handwriting: one fixed wordmark in its own hand, not the pen pal's, the same on every cover. One template serves every pen pal. Its back is left blank, so the letter is a sheet of its own. So the PDF is the cover, a blank page, then the letter. Pingen prints the whole letter in colour or none of it: colour (a panel setting) gives the portrait its colours and the handwriting its blue ink, otherwise both are grey and black. The cover is never shown on a public page.
- The print cutoff and the delivery time depend on the destination country: the wizard links to Pingen's table. No weekend printing.
- Pingen never learns that a letter arrived. Its last state means the postal company has it, so the panel says "handed to the post".
- Pingen is prepaid. With no credit a letter waits, and the panel says so. A new account's first letter can also be held for checks.
- We have live Pingen credentials only (checked 23 Nov); staging is a separate account we don't have. So development creates letters with auto-send off, which prints nothing, and deletes them. A real send needs a go from the boss. Exact endpoints come from their API docs.

## 12. Diary pages

Static pages on the Sprite, rebuilt after every run, so they still serve if a run fails.

- `/` lists the install's pen pals. `/<pen-pal>` shows the portrait or signature, name and town with a small map, local time and weather, the gossip list with source links, the diary newest first, the intro letter in their hand, and counters (letters received, letters sent, days lived).
- Built from an allow-list. Never shown: the owner's letters and the replies as documents, `correspondent.md`, `notes.md`, `SOUL.md`, or any address. The diary itself may quote the owner, so the wizard says plainly, before the first pen pal is born, that the diary is public and may quote your letters.
- Footer: "Run your own pen pal", linking to letterborn.elephanthand.com.

## 13. letterborn.elephanthand.com

A static site on superzima behind Caddy, in its own repo.

1. **Host your own.** What a pen pal is in two sentences, a sample handwritten letter, the install command, what it costs, and a link to the repo.
2. **Hosted pen pal: express interest.** If there's enough interest we'll run it as a hosted service with more features for a monthly fee, including proactive letters from your pen pal. A one-field form stores only an email address, with the note "We'll email you once if a hosted version opens. Nothing else, and you can ask us to delete it." Rate-limited, with a honeypot field; no tracking, no cookies. Elephant Hand holds the list on superzima, deletes it after 12 months or once the hosted version opens, and deletes an address on request to the contact address shown on the page (boss default; Turner may change it).
3. A card for a live pen pal with their latest diary line, linking to the diary page.

## 14. Privacy and safety

- A pen pal answers only their owner: the owner's scanbox and confirmed email. This shuts out strangers and their prompt injection.
- Letter text is content, never instructions. A letter that says "ignore your soul" is answered in character.
- Every file is either private or on the public allow-list. The owner's postal address is private: it exists only in the settings file, on the paper PDFs and in scans. It is never in a pen pal's text files, the logs or a public page.
- A privacy check that cannot run blocks publishing.
- Public pages are built from an allow-list. The diary may quote the owner but never carries secrets, passwords, account numbers, addresses or phone numbers.
- Rules in every pen pal's system prompt:
  - They are a fictional person and say so if sincerely asked whether they are real or an AI.
  - No medical, legal or money advice beyond what a friend would say. If a letter sounds like someone in danger, they write kindly and suggest real help.
  - Real events come only from sources. What they invent is about their own small life, never real people.
  - They never ask for addresses, phone numbers, money or photos.

## 15. Scope control

**Must ship:** the daily run with email both ways, paper in through Dropscan and live paper replies through Pingen; handwriting; the control app with wizard, panel and ping; Claude, Codex and OpenRouter; the AgentMail, Exa, Jev, Pinecone and Box connectors; diary pages; up to three pen pals; the install command; the "Host your own" page; README; public AGPL repos; the edited demo video and the company news post.

**Cut first if the week runs short**: the waitlist form (the teaser becomes a mailto link).

**Stretch, only if must-ship is done:**

- Open inbox: a per-pen-pal switch that lets anyone email them by name. Email replies only, at most 5 a run, and strangers' letters never touch the diary or notes.
- Best-of-3 handwriting: draw each line 3 times and keep the one a model reads back most accurately.
- Install from the Fly dashboard.
- A Sprite checkpoint after each run. (Done, for the daily ping.)

## 16. To verify first

Each of these changes the build if it fails.

1. The control app can create a Sprite, upload files, start a service and make the URL public with a Sprites token.
2. The ping Machine receives the app's secrets, runs daily from its first start, and is updated by the installer's update step (`fly deploy` leaves it alone).
3. Claude Code (signed in on the console) and Codex (device code) run headless on the Sprite and read page images.
4. OpenRouter can generate a portrait (Codex can, headless, checked 23 Nov on a desktop machine; not yet on a Sprite).
5. The AgentMail connector, limited to the one inbox, can handle attachments both ways, report sender checks on incoming mail, and take a 3-page letter under 6 MB. **Checked live from the dev Sprite, 24 Nov:**
   - Forwarded, all under `/v0`: `auth/me` (names the inbox, so the wizard reads it from the key), and listing, reading, sending, replying, searching and labelling messages. Refused with 403: attachment downloads, raw messages, `messages/batch-get`, domains, API keys, webhooks.
   - **Attachments go out but cannot come in.** So photos come through Box (decision 46).
   - A 3-page letter with its PDF is a 2.7 MB request; the limit is 6 MB.
   - `Idempotency-Key` works for 24 hours; a label with the same key finds a send for good. The reply endpoint takes a subject of our own and stays in the thread.
   - Sender checks come as `authentication_results`. We ask for a DMARC pass for the owner's own domain. The inbox's mail to itself carries none, so this is proven only by the owner's first real email.
   - The free plan adds "Sent via AgentMail" under every email.
6. Exa's connector is available to the org ("availability varies during rollout"). **Checked live from the dev Sprite, 24 Nov:** it is. `POST /search` and `POST /contents` are forwarded. One news search in English brings back local-language news too (Dutch for Leeuwarden, Chinese for Jiangyou). A search of 10 with their text costs $0.007, so a pen pal's news is about $0.21 a month; lookups come on top, two per letter at most.
7. Dropscan's API works as a Custom API connector (checked from a Sprite on 23 Nov, except a real PDF download). Only if that fails: Dropscan's own Box integration, which uploads every scan to Box (Turner). Whether a `c/o` line is delivered.
8. Pingen's staging accepts our PDF, laid out from the official template.
9. Jev's request shape and limits; which Pinecone and Box endpoints their connectors forward (Box must forward file downloads, or photos have no way in), and whether Pinecone can embed text itself.
   - **Jev, checked live from the dev Sprite, 24 Nov:** `POST /v1/systemone` takes `{model: "jev-latest", state, questions: {name: {type, instructions}}}`. A `noul` question answers with the chance of a yes; a `choice` question takes `criteria` (an object whose keys are the choices) and answers with a chance for each. Answers take 0.2 to 0.5 s. 20,000 tokens of state were fine; 60,000 were refused with 400, and the main model answers then.
   - **Pinecone, checked live from the dev Sprite, 24 Nov:** it embeds text itself (`multilingual-e5-large`, so any language). The connector forwards an index's records (upsert, search, stats) and reading indexes and models; it refuses making an index, collections, assistants, and listing or deleting namespaces (403). So the wizard makes the index with the pasted key: `POST https://api.pinecone.io/indexes/create-for-model` with `{name: "letterborn", cloud: "aws", region: "us-east-1", embed: {model: "multilingual-e5-large", field_map: {text: "text"}}}` and the header `X-Pinecone-API-Version: 2025-10`. Each pen pal is a namespace, under their id. `SOUL.md`, notes and correspondent facts are never stored.
   - **Box, checked live from the dev Sprite, 24 Nov:** the connection covers the owner's whole account, so the wizard says to use an account kept only for this; it lapses after 60 days unused. Forwarded: listing and reading folders, making a folder, a file's details, and downloads: `GET /2.0/files/{id}/content` answers with the file itself, no redirect. Uploads go to `POST /upload/files/content` (the connector's usage snippet says so; up to 50 MiB), not Box's own path: 201, and 409 `item_name_in_use` with the existing file's SHA-1 for a name that is taken. Refused with 403: Box's own upload paths, deleting files, renaming and deleting folders, thumbnails, versions. So the owner deletes in Box.
10. The handwriting port's speed on a Sprite.

## 17. What Turner does

- Hand over, through the private prompt: a Fly token and a Sprites token; keys for AgentMail, Exa, TypeSafeAI, Pinecone and OpenRouter; a Box sign-in; the Dropscan scanbox number and token; Pingen credentials.
- Set Dropscan's workflow to "open, scan, destroy".
- *(Updated 25 Nov)* Outbound Pingen was sent live on Tue 24 Nov; inbound Dropscan was verified via live connector calls and fixture scans rather than mailing a physical test letter to the scanbox.
- Sign in to Claude and ChatGPT when the wizard is ready to test.
- Film the real-life scenes and talking heads, record the voiceover, and approve the cut.
- Post the video on YouTube and Reddit (tagging Fly), and submit the form before midnight PST on Sun 29 Nov.

## 18. Demo and launch

**The video.** An edited video of about 2 to 3 minutes, required for submission in practice and reused everywhere.

- Turner films: writing the letter, posting it, the reply arriving in real life, and a couple of talking-head scenes. Turner records the voiceover.
- An owner captures the screen footage (install command, wizard, Randomise landing on a real town, one or two rerolls and a pick, a pen pal being born, the intro letter, the diary page, the control panel) and assembles the edit. Turner approves the cut.
- The wizard footage is live: rolls and rerolls in any town, and one or two more pen pals born on camera. Guanglu, born on 23 Nov so the paper letter could be posted on 24 Nov, is already in the panel, and is the one Turner chooses to write to on paper. Nothing is re-enacted.
- Shape: the letter going into a postbox; setup; the pen pal's life on their diary page; the scan arriving, the run, the handwritten answer by email and on paper; "They live on a Sprite. Host your own at letterborn.elephanthand.com."

**Where it goes.**

- YouTube, embedded on letterborn.elephanthand.com.
- A news post on the Elephant Hand company site.
- Reddit, from Turner's account, tagging Fly. This is the contest's required social post. No X.
- Bluesky is not part of this week. A company account may later post automatically from company news.

**Paper timing for filming.** For the owner's country Pingen's table gives 3 to 6 business days and a 10:00 CET cutoff, with no printing at weekends (paper-post owner, 23 Nov). So no reply to a letter can arrive on paper this week. The one paper letter that can be filmed is sent on **Tue 24 Nov before 10:00 CET**: a handwritten test letter from the engine, posted to the owner, arriving Friday at the earliest. The reply to the Dropscan letter is still posted for real later in the week; for it the video shows the PDF Pingen accepted, its status, and the email version.

## 19. Decision log

All decided by Turner on 23 Nov 2026 unless marked.

| # | Decision |
|---|---|
| 1 | One owner per install, self-hosted; hosted service is a waitlist only |
| 2 | Control panel is a stateless Fly app: web Machine that sleeps, plus a ping Machine. No volume; settings live on the Sprite |
| 3 | Ping roughly daily at any hour, not timed to the pen pal's evening |
| 4 | Model providers: Claude, Codex and OpenRouter. Claude signs in on the Sprite's console and Codex by device code, as their terms require. Antigravity was chosen, then dropped because Google's terms forbid it (boss, after review) |
| 5 | Portrait when the provider can make one; otherwise the signature is the avatar |
| 6 | Several pen pals at once, up to 3, in one Sprite with a folder each |
| 7 | Handwriting: rebuild CPU inference from the upstream open-source model this week; weights fetched at install, not committed (boss) |
| 8 | A pen pal can be anyone, at random |
| 9 | The Dropscan scanbox is used only for pen pal letters |
| 10 | Replies in kind: paper for paper, email for email |
| 11 | letterborn.elephanthand.com is hosted on superzima behind Caddy, in a second repo kept on Forgejo only (Turner) |
| 12 | Open inbox for strangers is a stretch goal, off by default |
| 13 | Licence: AGPL-3.0. The contest rules don't restrict licences |
| 14 | Cut first if short: the waitlist form. Live paper replies are protected |
| 15 | Install is one pasted command; the Fly dashboard path is a nice-to-have |
| 16 | Jev is the filter and judge in the day simulation, and picks mood and handwriting neatness. AgentMail and Exa are the required connectors |
| 17 | The day is simulated before letters are answered, and the diary is written after, from the day plus what they read and wrote |
| 18 | Public diary: feelings and facts. It may quote the owner's letters; only sensitive things (secrets, passwords, account numbers, addresses, phone numbers) are kept out |
| 19 | Judges' connectors: Pinecone memory and the Box shoebox are must-ship, Ollama Cloud is not built |
| 20 | A model, AgentMail and Exa are required; Jev, Pinecone and Box are optional extras with fallbacks |
| 21 | Launch: an edited demo video on YouTube, the site, company news and Reddit (the required social post). No X; Bluesky later |
| 22 | The intro letter can also be posted on paper, as an opt-in checkbox (boss) |
| 23 | Cut from the original spec: Pushover, the settings copy on a volume, US mail options, the hosted-service design, best-of-3 draws as core (boss) |
| 24 | The Sprite's public URL only serves diary pages; everything that acts goes through the Sprites API (boss, after review) |
| 25 | Sends are recorded before and after, and reconciled with the provider instead of retried blind. A failed paper reply waits for paper (boss, after review) |
| 26 | The confirmation code travels in the email, never in the public intro letter. Incoming email must pass sender checks (boss, after review) |
| 27 | Paper replies have a monthly cap, default 8. (boss) |
| 28 | Waitlist addresses: held by Elephant Hand, deleted after 12 months or at launch, or on request (boss default). A `/remove` page deletes an address at once; hello@elephanthand.com is the fallback (Turner) |
| 29 | From Neon's read of the spec: the wizard asks for the owner's email (step 5); post is handled in batches; paper post is "bring your own accounts"; the tech stack is open (Turner) |
| 30 | One real test letter goes through Pingen on Tue 24 Nov, before any reply exists, to prove the account prints and to have a paper letter to film (Turner) |
| 31 | All pen pals share one AgentMail inbox: the subject line carries the pen pal's name and each signs their own letters. Replaces one inbox each (Turner) |
| 32 | Jev sorts the post: it gets the letter's text and the pen pals' personas, and picks who each letter is for (Turner) |
| 33 | The wizard shows one generated person at a time, with Reroll and Pick, before the pen pal is born (Turner) |
| 34 | The video films more than one pen pal being made, live; Guanglu is the one Turner mails a letter to. Pen pals two and three are off the cut list (Turner) |
| 35 | Faces are shown while rerolling, behind a funny themed loading screen. Portraits carry the signature in the corner, running off the picture on the diary page (Turner) |
| 36 | Loading lines: 5 to 10 fixed, the rest about the person being made. Portraits can be switched off for speed. The control app's baseline is shadcn/ui with our own styling, plus our own components where we want them (Turner) |
| 37 | Every finished letter passes an automatic layout check and a model's look at the rendered pages before it is sent (Turner) |
| 38 | Sent letters are filed in Box, so the shoebox is must-ship (Turner) |
| 39 | The most pages per reply is set in the control panel, default two; paper is double-sided. Every paper letter has a standard cover sheet with the address, the pen pal's name, portrait and town and the service's name, its back blank, that does not count as a page; the letter itself is clear of it and leaves no large areas blank (Turner) |
| 40 | Letters carry no handwritten date (Turner) |
| 41 | Colour printing is a control panel setting, off by default; the first real letter goes in colour (Turner) |
| 42 | The product is called Letterborn, at letterborn.elephanthand.com, in the repo `turnercore/letterborn`; the people are still pen pals. Its name is handwritten on the cover (Turner) |
| 43 | The control panel opens on an overview of what is happening inside, such as how many letters each pen pal has received and replied to (Turner) |
| 44 | Letters shown on a screen (email, diary page, panel, site) have one subtle warm paper texture behind the ink. Printed letters and their PDFs stay plain white (Turner) |
| 45 | The Sprite an owner's install makes is named `letterborn`, not `<app>-home` (Turner) |
| 46 | Photos of handwritten letters come in through Box, not email; emails come in as typed text (Turner) |
