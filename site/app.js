import {
  GROUPS,
  LABELS,
  chooseDay,
  formatDate,
  halfHourStates,
  validateFeed,
} from "./schedule.js";

const FEED_URL = "data/kyiv-region.json";

function el(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function pad(n) {
  return String(n).padStart(2, "0");
}

function timeRange(i) {
  const start = i * 30;
  const end = start + 30;
  const fmt = (m) => `${pad(Math.floor(m / 60))}:${pad(m % 60)}`;
  return `${fmt(start)}-${fmt(end)}`;
}

function drawHead(thead) {
  thead.replaceChildren();
  const tr = el("tr");
  const first = el("th", "Черга");
  first.setAttribute("scope", "col");
  tr.append(first);
  for (let h = 0; h < 24; h += 1) {
    const th = el("th", pad(h));
    th.setAttribute("scope", "col");
    th.setAttribute("colspan", "2");
    tr.append(th);
  }
  thead.append(tr);
}

function drawBody(tbody, day) {
  tbody.replaceChildren();
  for (const group of GROUPS) {
    const label = group.replace("GPV", "");
    const tr = el("tr");
    tr.setAttribute("data-group", group);
    const th = el("th", label);
    th.setAttribute("scope", "row");
    tr.append(th);
    halfHourStates(day[group]).forEach((state, i) => {
      const td = el("td");
      td.className = "cell";
      td.dataset.state = state;
      td.setAttribute("title", `Черга ${label}, ${timeRange(i)}: ${LABELS[state]}`);
      td.append(el("span", LABELS[state]));
      td.firstChild.className = "sr";
      tr.append(td);
    });
    tbody.append(tr);
  }
}

function showError(reason) {
  const status = document.getElementById("status");
  status.textContent = `Помилка: не вдалося завантажити графік (${reason})`;
  status.hidden = false;
  document.getElementById("schedule").hidden = true;
  document.getElementById("day").hidden = true;
  document.body.dataset.state = "error";
}

async function loadFeed() {
  const response = await fetch(FEED_URL, { cache: "no-cache" });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  let feed;
  try {
    feed = await response.json();
  } catch {
    throw new Error("bad JSON");
  }
  return validateFeed(feed);
}

function render(fact) {
  const select = document.getElementById("day");
  const table = document.getElementById("schedule");
  const keys = Object.keys(fact.data).sort((a, b) => Number(a) - Number(b));
  const chosen = chooseDay(fact, Date.now());

  for (const key of keys) {
    const option = el("option", formatDate(Number(key)));
    option.setAttribute("value", key);
    select.append(option);
  }
  select.value = chosen.key;
  select.hidden = keys.length === 1;

  const note = document.getElementById("note");
  note.hidden = chosen.isToday;
  if (!chosen.isToday) {
    note.textContent = `Графіка на сьогодні ще немає. Показано ${formatDate(Number(chosen.key))}.`;
  }

  drawHead(table.tHead);
  const draw = (key) => {
    const date = formatDate(Number(key));
    drawBody(table.tBodies[0], fact.data[key]);
    document.getElementById("date").textContent = date;
    table.caption.textContent = `Графік на ${date}`;
  };
  draw(chosen.key);
  select.addEventListener("change", () => draw(select.value));

  document.getElementById("update").textContent = fact.update;
  document.getElementById("status").hidden = true;
  table.hidden = false;
  document.body.dataset.state = "ready";
}

async function main() {
  let fact;
  try {
    fact = await loadFeed();
  } catch (err) {
    showError(err instanceof Error ? err.message : "unknown");
    return;
  }
  render(fact);
}

main();
