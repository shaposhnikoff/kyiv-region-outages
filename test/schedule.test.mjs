import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { parseSchedule, shouldPublish } from '../scripts/schedule.mjs';
import { parseTelegram } from '../scripts/telegram.mjs';

const seed = JSON.parse(readFileSync(new URL('../seed/kyiv-region.json', import.meta.url)));
const now = new Date('2026-12-03T22:30:00Z');
const htmlWithFact = (fact) => `
  <div class="m-attention__text"><p>Test <strong>notice</strong>.</p><p>Another line.</p></div>
  <script>
    DisconSchedule.fact = ${JSON.stringify(fact, null, 2)};
    DisconSchedule.preset = ${JSON.stringify(seed.preset)};
  </script>`;

test('parses both embedded objects and validates the current Kyiv day', () => {
  const snapshot = parseSchedule(htmlWithFact(seed.fact), now);
  assert.deepEqual(snapshot.fact, seed.fact);
  assert.deepEqual(snapshot.preset, seed.preset);
  assert.equal(snapshot.attention.text, 'Test notice.\nAnother line.');
  assert.equal(snapshot.lastUpdated, now.toISOString());
  assert.throws(() => parseSchedule(htmlWithFact(seed.fact), new Date('2026-12-04T22:01:00Z')), /current Kyiv/);
});

test('rejects a challenge page or an incomplete group', () => {
  assert.throws(() => parseSchedule('<html>Unavailable</html>', now), /Missing a complete/);
  const fact = structuredClone(seed.fact);
  delete fact.data[fact.today]['GPV4.1']['24'];
  assert.throws(() => parseSchedule(htmlWithFact(fact), now), /Invalid DTEK hourly slots/);
});

function telegramHtml(groups) {
  return `<meta property="og:title" content="Київська область">
    <div data-post="regional/123">
      <time datetime="2026-12-03T20:35:09Z"></time>
      <div class="js-message_reply_text">Unrelated older graph</div>
      <div class="js-message_text">Графік відключення світла на завтра.<br>04.12.2026<br>${groups}</div>
    </div>`;
}

test('Telegram fallback maps half-hours, requires all groups and cannot override official data', () => {
  const groups = Object.keys(seed.preset.sch_names).map((group) =>
    `Підгрупа ${group.slice(3)} відключення:<br>з 01:30 до 05:00<br>з 22:30 до 24:00<br>`);
  const fallback = parseTelegram(telegramHtml(groups.join('')), now, seed.preset, 'regional');
  assert.equal(fallback.meta.source, 'telegram');
  assert.equal(fallback.meta.messageId, '123');
  const slots = fallback.fact.data[fallback.fact.today]['GPV4.1'];
  assert.deepEqual([slots['1'], slots['2'], slots['3'], slots['23'], slots['24']],
    ['yes', 'second', 'no', 'second', 'no']);
  assert.throws(() => parseTelegram(telegramHtml(groups.slice(1).join('')), now, seed.preset, 'regional'), /12 groups/);
  assert.throws(() => shouldPublish(fallback, seed), /conflicts/);
  const yesterday = structuredClone(seed);
  const previousDay = yesterday.fact.today - 86_400;
  yesterday.fact.today = previousDay;
  yesterday.fact.data[previousDay] = structuredClone(seed.fact.data[seed.fact.today]);
  yesterday.lastUpdated = '2026-12-03T21:45:00Z';
  assert.throws(() => shouldPublish(fallback, yesterday), /conflicts/);
  const official = parseSchedule(htmlWithFact(seed.fact), new Date(now.getTime() + 60_000));
  assert.equal(shouldPublish(official, fallback), true);
});

test('unchanged data is only published at the freshness interval', () => {
  const prior = parseSchedule(htmlWithFact(seed.fact), now);
  const soon = parseSchedule(htmlWithFact(seed.fact), new Date(now.getTime() + 60_000));
  const later = parseSchedule(htmlWithFact(seed.fact), new Date(now.getTime() + 6 * 3_600_000));
  assert.equal(shouldPublish(soon, prior), false);
  assert.equal(shouldPublish(later, prior), true);
  assert.throws(() => shouldPublish(prior, soon), /roll back/);
});
