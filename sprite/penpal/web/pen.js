// Their signature and first letter are written as you watch. Any trouble, and the picture is simply there.
// The drawing is as letterborn.elephanthand.com does it (public/site.js in letterborn-site).
const still = matchMedia("(prefers-reduced-motion: reduce)");
const button = document.querySelector(".pen");
const sheets = [...document.querySelectorAll("img.sheet[data-strokes]")];
const where = new Map();  // picture -> its strokes
let busy = 0;
let asked, written;  // one hand writes: each waits for the one before, in the order of the page
for (const img of document.querySelectorAll("img[data-strokes]")) {
  where.set(img, img.dataset.strokes);
  still.matches ? show(img) : wait(img);
}

if (button && sheets.length) {
  button.hidden = still.matches;
  still.addEventListener("change", () => button.hidden = still.matches);
  button.addEventListener("click", () => {
    if (busy) return dispatchEvent(new Event("enough"));
    dispatchEvent(new Event("again"));
    asked = written = undefined;
    for (const img of sheets) {
      img.dataset.strokes = where.get(img);
      wait(img);
    }
  });
}

function show(img) { img.removeAttribute("data-strokes"); }  // the style sheet hides it while it has this

function working(more) {
  busy += more;
  button.textContent = busy ? "Show it all" : "Replay writing";
}

function wait(img) {
  const letter = button && sheets.includes(img);
  const waits = new AbortController();
  const finished = () => {
    if (letter && !waits.signal.aborted) working(-1);
    waits.abort();
  };
  if (letter) working(1);
  const strokes = fetch(where.get(img)).then((answer) => answer.json());
  const here = asked = Promise.allSettled([asked]).then(() => strokes);
  here.catch(() => { show(img); finished(); });
  const seen = new IntersectionObserver(async (changes) => {
    if (!changes[changes.length - 1].isIntersecting) return;
    seen.disconnect();
    const begun = performance.now();
    let writing = false;
    try {
      const page = await here;
      if (!waits.signal.aborted && !still.matches && performance.now() - begun < 3000) {
        write(img, page, finished);
        writing = true;
      }
    } catch {}
    show(img);
    writing || finished();
  });
  seen.observe(img);
  addEventListener("enough", () => {
    seen.disconnect();
    show(img);
    finished();
  }, {signal: waits.signal});
}

function write(img, {size, pen_width, ink: colour, strokes}, finished) {
  const canvas = document.createElement("canvas");
  canvas.className = img.className;
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", img.alt);
  const width = img.clientWidth, scale = (width * Math.min(devicePixelRatio, 2)) / size[0];
  canvas.width = size[0] * scale;
  canvas.height = size[1] * scale;
  canvas.style.width = `${width}px`;
  const ink = canvas.getContext("2d");
  ink.scale(scale, scale);
  Object.assign(ink, {strokeStyle: `rgb(${colour})`, lineWidth: pen_width, lineCap: "round"});
  const turn = written;
  let finish;
  written = new Promise((resolve) => finish = resolve);
  let done = false, stroke = 0, point = 0, budget = 0, time = 0, before;
  const end = () => {
    done = true;
    away.disconnect();
    finish();
    finished();
  };
  const drawn = new AbortController();
  const {signal} = drawn;
  const stop = () => {
    end();
    drawn.abort();
    canvas.replaceWith(img);
  };
  const away = new IntersectionObserver((changes) => changes[changes.length - 1].isIntersecting || stop());  // do not keep the next waiting
  const tick = () => {
    if (done) return;
    try {
      const now = performance.now();
      const step = Math.min((now - (before ?? now)) / 1000, 0.25);  // a hidden tab picks up where it left off
      before = now;
      time += step;
      budget += 150 * Math.exp(0.3 * time) * step;  // points: a hand's pace at first, then ever faster
      ink.beginPath();
      while (budget > 0 && stroke < strokes.length) {
        const p = strokes[stroke];
        const b = p[point], a = p[point - 1] ?? b, c = p[point + 1] ?? b, d = p[point + 2] ?? c;
        ink.moveTo(...b);  // Catmull-Rom, as the hand draws it; 0.01 because a canvas skips a dot of no length
        ink.bezierCurveTo(b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6, c[0] - (d[0] - b[0]) / 6, c[1] - (d[1] - b[1]) / 6, c[0] + 0.01, c[1]);
        budget--;
        if (++point > p.length - 2) {
          const next = strokes[++stroke]?.[(point = 0)];
          budget -= next ? 4 + Math.min(Math.hypot(next[0] - c[0], next[1] - c[1]), 60) / 2 : 0;  // the pen in the air
        }
      }
      ink.stroke();
      if (stroke < strokes.length) return requestAnimationFrame(tick);
    } catch {
      return stop();
    }
    end();  // the drawing stays: it is sharper than the picture
  };
  img.replaceWith(canvas);
  away.observe(canvas);
  addEventListener("enough", () => done || stop(), {signal});
  addEventListener("again", () => canvas.closest("a") && stop(), {signal});
  still.addEventListener("change", stop, {signal});
  addEventListener("resize", () => canvas.clientWidth === width || stop(), {signal});  // the drawing has one size
  for (const event of ["beforeprint", "pagehide"]) addEventListener(event, stop, {signal});
  Promise.resolve(turn).then(() => requestAnimationFrame(tick));
  return stop;
}

for (const t of document.querySelectorAll("time[data-zone]"))
  t.textContent = new Date().toLocaleTimeString("en-GB", {timeZone: t.dataset.zone, hour: "2-digit", minute: "2-digit"});
