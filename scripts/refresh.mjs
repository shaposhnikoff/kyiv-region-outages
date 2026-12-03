import { appendFile, mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { dirname } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import { parseSchedule, shouldPublish, validateFact } from './schedule.mjs';
import { parseTelegram } from './telegram.mjs';

function sourceUrl(variable) {
  const value = process.env[variable];
  if (!value) throw new Error(`${variable} is required`);
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.username || url.password) {
    throw new Error(`${variable} must be an HTTPS URL without credentials`);
  }
  return url;
}

async function fetchDtek() {
  const url = sourceUrl('DTEK_SCHEDULE_URL');
  const { chromium } = await import('playwright');
  const browser = await chromium.launch();
  try {
    const page = await browser.newPage({ locale: 'uk-UA', timezoneId: 'Europe/Kyiv' });
    for (let attempt = 1; attempt <= 3; attempt++) {
      try {
        const response = await page.goto(url.href, { waitUntil: 'domcontentloaded', timeout: 30_000 });
        if (!response?.ok() || new URL(response.url()).origin !== url.origin) {
          throw new Error('The operator page did not return an expected successful response');
        }
        const html = await response.text();
        return parseSchedule(html, new Date(), { status: response.status(), attempt });
      } catch (error) {
        const message = error.message.split('\n')[0].replaceAll(url.href, '[configured source]');
        console.warn(`Operator fetch ${attempt}/3: ${message}`);
        if (attempt < 3) await delay(2_000 * attempt);
      }
    }
    throw new Error('No complete current schedule received from the operator');
  } finally {
    await browser.close();
  }
}

async function readPublishedSchedule() {
  if (!process.env.PUBLISHED_SCHEDULE_URL) return null;
  const url = sourceUrl('PUBLISHED_SCHEDULE_URL');
  url.searchParams.set('check', process.env.GITHUB_RUN_ID ?? String(Date.now()));
  const response = await fetch(url, { redirect: 'error', signal: AbortSignal.timeout(15_000) });
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`Published feed returned HTTP ${response.status}`);
  const schedule = await response.json();
  if (schedule.regionId !== 'kyiv-region' || schedule.lastUpdateStatus?.ok !== true) {
    throw new Error('Unexpected response from the published feed');
  }
  validateFact(schedule.fact, new Date(schedule.lastUpdated));
  return schedule;
}

async function fetchSchedule(current) {
  try {
    return await fetchDtek();
  } catch (error) {
    console.warn(`${error.message.split('\n')[0]}. Checking Telegram.`);
  }
  const url = sourceUrl('TELEGRAM_SCHEDULE_URL');
  const [, channel] = /^\/s\/([\w]+)\/?$/.exec(url.pathname) ?? [];
  if (!channel) throw new Error('TELEGRAM_SCHEDULE_URL must be a public channel timeline');
  const baseline = current ?? JSON.parse(await readFile(new URL('../seed/kyiv-region.json', import.meta.url), 'utf8'));
  const response = await fetch(url, { redirect: 'error', signal: AbortSignal.timeout(15_000) });
  if (!response.ok) throw new Error(`Telegram returned HTTP ${response.status}`);
  return parseTelegram(await response.text(), new Date(), baseline.preset, channel);
}

const [command, ...arguments_] = process.argv.slice(2);
const [htmlFile, fixtureTime, fixtureOutput] = arguments_;

async function main() {
  if (command && command !== '--html') throw new Error('Use no arguments or --html FILE ISO_TIMESTAMP OUTPUT');
  const destination = command === '--html' ? fixtureOutput : (process.env.SCHEDULE_OUTPUT ?? 'data/kyiv-region.json');
  if (!destination || (command === '--html' && (!htmlFile || !fixtureTime || arguments_.length !== 3))) {
    throw new Error('Offline replay requires --html FILE ISO_TIMESTAMP OUTPUT');
  }
  const current = command === '--html' ? null : await readPublishedSchedule();
  const schedule = command === '--html'
    ? parseSchedule(await readFile(htmlFile, 'utf8'), new Date(fixtureTime))
    : await fetchSchedule(current);
  if (!shouldPublish(schedule, current)) {
    console.log('Published schedule remains current');
    return;
  }
  const bytes = `${JSON.stringify(schedule, null, 2)}\n`;
  if (Buffer.byteLength(bytes) >= 128 * 1024 - 1) throw new Error('Feed exceeds the Deye HMI size limit');
  await mkdir(dirname(destination), { recursive: true });
  const temporary = `${destination}.${process.pid}.tmp`;
  await writeFile(temporary, bytes, { flag: 'wx' });
  await rename(temporary, destination);
  console.log(`Validated ${schedule.meta.source ?? 'DTEK'} schedule for ${schedule.fact.today}: ${schedule.fact.update} Kyiv, ${Buffer.byteLength(bytes)} bytes`);
  if (process.env.GITHUB_OUTPUT && command !== '--html') {
    await appendFile(process.env.GITHUB_OUTPUT, 'updated=true\n');
  }
}

try {
  await main();
} catch (error) {
  console.error(error.message.split('\n')[0]);
  process.exitCode = 1;
}
