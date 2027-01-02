export const GROUPS = [
  "GPV1.1", "GPV1.2", "GPV2.1", "GPV2.2", "GPV3.1", "GPV3.2",
  "GPV4.1", "GPV4.2", "GPV5.1", "GPV5.2", "GPV6.1", "GPV6.2",
];

export const LABELS = {
  on: "світло є",
  off: "світла немає",
  maybe: "можливе відключення",
};

const SLOT_STATES = {
  yes: ["on", "on"],
  no: ["off", "off"],
  first: ["off", "on"],
  second: ["on", "off"],
  maybe: ["maybe", "maybe"],
  mfirst: ["maybe", "on"],
  msecond: ["on", "maybe"],
};

const HOURS = Array.from({ length: 24 }, (_, i) => String(i + 1));

function isPlainObject(value) {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function sameKeys(obj, expected) {
  const keys = Object.keys(obj).sort();
  const want = [...expected].sort();
  return keys.length === want.length && keys.every((k, i) => k === want[i]);
}

export function validateFeed(feed) {
  if (!isPlainObject(feed)) throw new Error("feed is not an object");
  if (feed.regionId !== "kyiv-region") throw new Error("wrong regionId");
  const fact = feed.fact;
  if (!isPlainObject(fact)) throw new Error("fact is missing");
  if (typeof fact.update !== "string" || !/^\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}$/.test(fact.update)) {
    throw new Error("bad update");
  }
  if (!Number.isInteger(fact.today)) throw new Error("bad today");
  if (!isPlainObject(fact.data) || Object.keys(fact.data).length === 0) {
    throw new Error("bad data");
  }
  if (!Object.prototype.hasOwnProperty.call(fact.data, String(fact.today))) {
    throw new Error("today is not in data");
  }
  for (const [key, day] of Object.entries(fact.data)) {
    if (!/^\d{10}$/.test(key)) throw new Error("bad day key");
    if (!isPlainObject(day) || !sameKeys(day, GROUPS)) throw new Error("bad groups");
    for (const group of GROUPS) {
      const slots = day[group];
      if (!isPlainObject(slots) || !sameKeys(slots, HOURS)) throw new Error("bad slots");
      for (const hour of HOURS) {
        const value = slots[hour];
        if (typeof value !== "string" || !Object.prototype.hasOwnProperty.call(SLOT_STATES, value)) {
          throw new Error("bad slot value");
        }
      }
    }
  }
  return fact;
}

export function halfHourStates(slots) {
  const cells = [];
  for (const hour of HOURS) {
    cells.push(...SLOT_STATES[slots[hour]]);
  }
  return cells;
}

function kyivParts(epochSeconds) {
  const fmt = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Kyiv",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
  const parts = {};
  for (const part of fmt.formatToParts(new Date(epochSeconds * 1000))) {
    parts[part.type] = part.value;
  }
  return parts;
}

export function kyivDate(epochSeconds) {
  const p = kyivParts(epochSeconds);
  return `${p.year}-${p.month}-${p.day}`;
}

export function formatDate(epochSeconds) {
  const p = kyivParts(epochSeconds);
  return `${p.day}.${p.month}.${p.year}`;
}

export function chooseDay(fact, nowMs) {
  const today = kyivDate(nowMs / 1000);
  const keys = Object.keys(fact.data).sort((a, b) => Number(a) - Number(b));
  const match = keys.find((key) => kyivDate(Number(key)) === today);
  if (match !== undefined) return { key: match, isToday: true };
  return { key: String(fact.today), isToday: false };
}
