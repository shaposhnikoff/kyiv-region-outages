import { createHash } from 'node:crypto';
import { parse } from 'parse5';

const kyivClock = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Europe/Kyiv', dateStyle: 'short', timeStyle: 'short',
});
export const groups = Array.from({ length: 6 }, (_, index) => [`GPV${index + 1}.1`, `GPV${index + 1}.2`]).flat();
const hours = Array.from({ length: 24 }, (_, index) => String(index + 1));
const statuses = new Set(['yes', 'no', 'first', 'second', 'maybe', 'mfirst', 'msecond']);
const hash = (text) => createHash('sha256').update(text).digest('hex');

function extractAssignment(scripts, field) {
  const pattern = new RegExp(`(?:^|[;\\n])\\s*DisconSchedule\\.${field}\\s*=\\s*(?=\\{)`);
  for (const script of scripts) {
    const match = pattern.exec(script);
    if (!match) continue;
    const start = match.index + match[0].length;
    let depth = 0;
    let inString = false;
    for (let offset = start; offset < script.length; offset++) {
      const character = script[offset];
      if (inString && character === '\\') {
        offset++;
      } else if (character === '"') {
        inString = !inString;
      } else if (!inString && character === '{') {
        depth++;
      } else if (!inString && character === '}' && --depth === 0) {
        return script.slice(start, offset + 1);
      }
    }
    break;
  }
  throw new Error(`Missing a complete DisconSchedule.${field} assignment`);
}

export function* walk(node) {
  yield node;
  for (const child of node.childNodes ?? []) yield* walk(child);
}

export function noticeText(node) {
  if (!node) return '';
  if (node.nodeName === '#text') return node.value;
  if (node.tagName === 'br') return '\n';
  const text = (node.childNodes ?? []).map(noticeText).join('');
  return node.tagName === 'p' ? `${text}\n` : text;
}

export function revisionKey(value) {
  const parts = /^(\d{2})\.(\d{2})\.(\d{4}) (\d{1,2}):(\d{2})$/.exec(value ?? '');
  if (!parts) throw new Error('Invalid DTEK publication timestamp');
  const [, day, month, year, hour, minute] = parts;
  const iso = `${year}-${month}-${day}T${hour.padStart(2, '0')}:${minute}:00.000Z`;
  const parsed = Date.parse(iso);
  if (!Number.isFinite(parsed) || new Date(parsed).toISOString() !== iso) {
    throw new Error('Invalid DTEK publication timestamp');
  }
  return iso;
}

export function validateFact(fact, now) {
  revisionKey(fact?.update);
  if (!Number.isInteger(fact.today) || !fact.data || !Object.hasOwn(fact.data, fact.today) ||
      kyivClock.format(fact.today * 1000) !== `${kyivClock.format(now).slice(0, 10)} 00:00`) {
    throw new Error('The official schedule does not contain the current Kyiv calendar day');
  }

  for (const [key, day] of Object.entries(fact.data)) {
    if (!/^\d{10}$/.test(key) || !kyivClock.format(Number(key) * 1000).endsWith(' 00:00')) {
      throw new Error('Invalid Kyiv calendar key in DTEK schedule');
    }
    if (!day || Object.keys(day).length !== groups.length || groups.some((group) => !day[group])) {
      throw new Error(`Incomplete DTEK group set for ${key}`);
    }
    for (const [group, slots] of Object.entries(day)) {
      if (Object.keys(slots).length !== hours.length || hours.some((hour) => !statuses.has(slots[hour]))) {
        throw new Error(`Invalid DTEK hourly slots for ${group} on ${key}`);
      }
    }
  }
}

export function kyivDateTime(date) {
  return kyivClock.format(date);
}

export function parseSchedule(html, now = new Date(), { status = 200, attempt = 1 } = {}) {
  const scripts = [];
  let notice;
  for (const node of walk(parse(html))) {
    if (node.tagName === 'script') {
      scripts.push((node.childNodes ?? []).map((child) => child.value ?? '').join(''));
    }
    if (node.attrs?.some(({ name, value }) => name === 'class' && value.split(/\s+/).includes('m-attention__text'))) {
      notice ??= node;
    }
  }
  const rawFact = extractAssignment(scripts, 'fact');
  const rawPreset = extractAssignment(scripts, 'preset');
  const fact = JSON.parse(rawFact);
  const preset = JSON.parse(rawPreset);
  const text = noticeText(notice).split('\n').map((line) => line.trim()).filter(Boolean).join('\n');
  return buildSchedule(fact, preset, now, { status, attempt, text, rawFact, rawPreset });
}

export function buildSchedule(fact, preset, now, {
  status = 200, attempt = 1, text = '', rawFact = JSON.stringify(fact), rawPreset = JSON.stringify(preset), source,
} = {}) {
  validateFact(fact, now);
  if (!preset?.data || !preset.sch_names || !preset.time_zone || !preset.time_type ||
      groups.some((group) => !preset.sch_names[group])) {
    throw new Error('Incomplete DTEK weekly template');
  }
  const lastUpdated = now.toISOString();
  return {
    regionId: 'kyiv-region', lastUpdated, fact, preset,
    regionAffiliation: 'Київська обл.',
    attention: { text },
    lastUpdateStatus: { status: 'parsed', ok: true, code: status, message: null, at: lastUpdated, attempt },
    meta: { schemaVersion: '1.0.0', contentHash: hash(`${rawFact}|${rawPreset}`), attentionHash: hash(text), ...source },
  };
}

export function shouldPublish(candidate, current) {
  const fetchedAt = Date.parse(candidate.lastUpdated);
  if (!current) return true;
  if (fetchedAt <= Date.parse(current.lastUpdated) || candidate.fact.today < current.fact.today) {
    throw new Error('Candidate would roll back the published schedule');
  }
  const candidateIsTelegram = candidate.meta.source === 'telegram';
  const currentIsTelegram = current.meta.source === 'telegram';
  const publishedDay = current.fact.data[candidate.fact.today];
  if (candidateIsTelegram && !currentIsTelegram && publishedDay) {
    const candidateDay = candidate.fact.data[candidate.fact.today];
    if (groups.some((group) => hours.some((hour) => candidateDay[group][hour] !== publishedDay[group][hour]))) {
      throw new Error('Telegram conflicts with the published DTEK schedule');
    }
    return candidate.fact.today !== current.fact.today;
  }
  if (candidate.fact.today === current.fact.today) {
    if (!candidateIsTelegram && currentIsTelegram) return true;
    if (revisionKey(candidate.fact.update) < revisionKey(current.fact.update)) {
      throw new Error('Candidate would roll back the published revision');
    }
  }
  return candidate.meta.contentHash !== current.meta.contentHash ||
    candidate.meta.attentionHash !== current.meta.attentionHash ||
    fetchedAt - Date.parse(current.lastUpdated) >= 6 * 60 * 60 * 1000;
}
