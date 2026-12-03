import { parse } from 'parse5';
import { buildSchedule, groups, kyivDateTime, noticeText, walk } from './schedule.mjs';

const valueOf = (node, attr) => node.attrs?.find(({ name }) => name === attr)?.value;
const hasClass = (node, name) => valueOf(node, 'class')?.split(/\s+/).includes(name);
const toMinutes = (time) => {
  const [hours, minutes] = time.split(':').map(Number);
  return hours * 60 + minutes;
};

function parseGroups(text) {
  const lines = text.split('\n').map((line) => line.trim());
  const data = {};
  let group;
  let slots;
  let seenInterval;

  function finishGroup() {
    if (!group) return;
    if (!seenInterval) throw new Error('Telegram group has no complete interval list');
    const pairs = ['yes', 'second', 'first', 'no'];
    data[group] = Object.fromEntries(Array.from({ length: 24 }, (_, hour) => [
      String(hour + 1), pairs[2 * slots[hour * 2] + slots[hour * 2 + 1]],
    ]));
  }

  for (const line of lines) {
    const header = /Підгрупа\s+(\d\.\d)\b/i.exec(line);
    if (header) {
      finishGroup();
      group = `GPV${header[1]}`;
      if (!groups.includes(group) || data[group]) throw new Error('Unexpected or duplicate Telegram group');
      slots = Array(48).fill(0);
      seenInterval = /без відключень/i.test(line);
      continue;
    }
    if (!group) continue;
    if (/без відключень/i.test(line)) {
      seenInterval = true;
      continue;
    }
    if (!/\d{1,2}:\d{2}/.test(line)) continue;
    const interval = /з\s+((?:[01]\d|2[0-3]):[03]0)\s+до\s+((?:[01]\d|2[0-3]):[03]0|24:00)\s*$/i.exec(line);
    if (!interval) throw new Error('Unrecognized Telegram outage interval');
    const start = toMinutes(interval[1]) / 30;
    const end = toMinutes(interval[2]) / 30;
    if (end <= start || slots.slice(start, end).includes(1)) throw new Error('Overlapping or reversed Telegram interval');
    slots.fill(1, start, end);
    seenInterval = true;
  }
  finishGroup();
  if (Object.keys(data).length !== groups.length) throw new Error('Telegram post does not contain all 12 groups');
  return data;
}

export function parseTelegram(html, now, preset, channel) {
  const nodes = Array.from(walk(parse(html)));
  const title = nodes.find((node) => node.tagName === 'meta' && valueOf(node, 'property') === 'og:title');
  if (!/київська область/i.test(valueOf(title ?? {}, 'content') ?? '')) {
    throw new Error('Telegram page is not identified as Kyiv Oblast');
  }

  const calendarDay = kyivDateTime(now).slice(0, 10);
  const [year, month, day] = calendarDay.split('-');
  const localDate = `${day}.${month}.${year}`;
  const utcMidnight = Date.parse(`${calendarDay}T00:00:00Z`);
  const midnight = [2, 3].map((offset) => utcMidnight - offset * 3_600_000)
    .find((time) => kyivDateTime(time) === `${calendarDay} 00:00`);
  const messages = nodes.filter((node) => valueOf(node, 'data-post')?.split('/')[0] === channel);

  // The public timeline lists messages from oldest to newest.
  for (const message of messages.reverse()) {
    const parts = Array.from(walk(message));
    const body = parts.find((node) => hasClass(node, 'js-message_text'));
    const text = noticeText(body);
    if (!/графік відключення світла/i.test(text) || !text.includes(localDate)) continue;

    // The newest dated full announcement must itself be valid.
    const sent = Date.parse(valueOf(parts.find((node) => node.tagName === 'time') ?? {}, 'datetime'));
    if (!Number.isFinite(sent) || sent > now.getTime() + 300_000 || now.getTime() - sent > 48 * 3_600_000) {
      throw new Error('Invalid or stale Telegram message timestamp');
    }
    const [sentDate, sentTime] = kyivDateTime(sent).split(' ');
    const [sentYear, sentMonth, sentDay] = sentDate.split('-');
    const today = midnight / 1000;
    const fact = { data: { [today]: parseGroups(text) }, today, update: `${sentDay}.${sentMonth}.${sentYear} ${sentTime}` };
    return buildSchedule(fact, preset, now, {
      source: { source: 'telegram', messageId: valueOf(message, 'data-post').split('/')[1] },
    });
  }
  throw new Error('No dated Telegram schedule is available for the current Kyiv day');
}
