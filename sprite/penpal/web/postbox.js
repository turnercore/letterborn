// A postcard to them, stamped, dropped in the box, and the answer written as it comes. pen.js, before this, holds the pen.
const postbox = document.querySelector(".postbox");
const form = postbox.querySelector("form"), desk = postbox.querySelector(".desk");
const at = (selector) => postbox.querySelector(selector);
const pause = (ms) => new Promise((resolve) => setTimeout(resolve, still.matches ? 0 : ms));
const name = postbox.dataset.name;
postbox.hidden = false;

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const card = Object.fromEntries([...new FormData(form)].map(([key, value]) => [key, value.trim()]));
  if (form.inert) return;
  if (!card.from || !card.text) {
    at(".trouble").textContent = "A postcard needs your name and a few words.";
    return;
  }
  form.inert = true;
  at(".trouble").textContent = "";
  const answered = send(card);
  answered.catch(() => {});  // it is asked for below
  await drop();
  form.hidden = true;
  desk.hidden = false;
  at(".doing").textContent = `${name} is reading your postcard…`;
  at(".doing").focus({preventScroll: true});
  desk.scrollIntoView({block: "start", behavior: still.matches ? "auto" : "smooth"});
  const looking = setTimeout(() => at(".doing").textContent = `${name} has found a pen…`, 5000);
  try {
    await lay(await answered.finally(() => clearTimeout(looking)));
  } catch (trouble) {
    desk.hidden = true;
    form.hidden = form.inert = false;
    at(".trouble").textContent = trouble.plain || "Your postcard did not get through. It is still here: try again.";
    at("form button").focus({preventScroll: true});
    form.scrollIntoView({block: "center"});
  }
  form.inert = false;
  form.classList.remove("stamped");
});

async function send(card) {
  const answer = await fetch(form.action, {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(card), signal: AbortSignal.timeout(60000),
  });
  const said = await answer.json().catch(() => ({}));
  if (answer.ok && said.image) return said;
  const full = answer.status === 429 && `${name}’s postbox is full for today. Check back tomorrow!`;
  throw Object.assign(new Error(), {plain: typeof said.error === "string" ? said.error : full});
}

async function drop() {
  if (still.matches) return;
  at(".out").scrollIntoView({block: "center", behavior: "smooth"});
  await pause(350);
  form.classList.add("stamped");
  await pause(900);
  const card = at(".card"), box = at(".box");
  box.scrollIntoView({block: "nearest", behavior: "smooth"});
  await pause(250);
  const from = card.getBoundingClientRect(), to = box.getBoundingClientRect();
  const small = (to.width * 0.66) / from.width;
  const x = to.left + to.width / 2 - from.left - from.width / 2;
  const y = to.top + to.height * 0.38 - from.top - from.height / 2;
  const deep = from.height * small;
  const moved = (down) => `translate(${x}px, ${y + down}px) scale(${small})`;
  const flight = card.animate([
    {transform: "none", clipPath: "inset(0)"},
    {transform: `translate(${x / 2}px, ${y / 2 - 40}px) scale(${(1 + small) / 2}) rotate(-3deg)`, clipPath: "inset(0)", offset: 0.35},
    {transform: moved(-deep / 2), clipPath: "inset(0)", offset: 0.65},
    {transform: moved(deep / 2), clipPath: "inset(0 0 100% 0)"},
  ], {duration: 1900, easing: "ease-in-out"});
  await flight.finished.catch(() => {});
}

async function lay({text, image, strokes}) {
  const picture = new Image();
  picture.src = `data:image/png;base64,${image}`;
  picture.alt = `${name}’s answer. Its words are below.`;
  picture.className = "sheet";
  await picture.decode();
  at(".blotter > .sheet").replaceWith(picture);
  at(".save").href = picture.src;
  at(".desk .typed").replaceChildren(...text.split(/\n\n+/).map((words) => {
    const p = document.createElement("p");
    p.textContent = words;
    return p;
  }));
  let stop;
  const again = () => {
    stop?.();
    at(".doing").textContent = `${name} is writing to you.`;
    written = undefined;  // not behind a letter further up that is still being written
    if (!still.matches) stop = write(picture, strokes, ready);
  };
  const ready = () => {
    at(".doing").textContent = `${name} wrote to you.`;
    at(".after").hidden = at(".desk details").hidden = false;
  };
  at(".after button").onclick = again;
  still.matches ? ready() : again();
}
