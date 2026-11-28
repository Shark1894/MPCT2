// Browser checks for time tracking and the Stats tab:
//   uvicorn app.main:app --port 8010   (EMPTY database)
//   MPCT_URL=http://localhost:8010/ MPCT_DB=postgresql://postgres@localhost:5432/mpct_e2e node tests/e2e/stats.e2e.cjs
// (MPCT_DB: the server's database, to seed review history for recall by stage)
const { execFileSync } = require('child_process');
const { chromium } = require('playwright');

const URL = process.env.MPCT_URL || 'http://localhost:8010/';
const SHOTS = process.env.MPCT_SHOTS;
const errors = [];
const check = (cond, msg) => {
  console.log((cond ? 'PASS ' : 'FAIL ') + msg);
  if (!cond) process.exitCode = 1;
};
const rows = (p) => p.evaluate(() => fetch('/api/time?tz=UTC').then((r) => r.json()));

(async () => {
  const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});
  const page = await browser.newPage({ viewport: { width: 1280, height: 1000 } });
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => m.type() === 'error' && !/status of 4/.test(m.text()) && errors.push(m.text()));
  await page.goto(URL);
  await page.waitForFunction(() => window.mpct?.timeTracking);

  const act = () => page.evaluate(() => mpct.currentActivity());
  check((await act()).activity === 'analysis', 'the board with no opening counts as free analysis');
  await page.click('#view-courses');
  check((await act()) === null, 'the Training hub is not counted');
  await page.click('#view-dashboard');
  check((await act()).activity === 'dashboard', 'the dashboard counts as openings');
  await page.click('#view-board');

  // a few seconds of activity on the board, then hand it to the server
  for (let i = 0; i < 4; i++) {
    await page.mouse.click(1200, 900);
    await page.waitForTimeout(1000);
  }
  await page.evaluate(() => mpct.timeTracking.flush());
  let d = await rows(page);
  const analysis = d.rows.find((r) => r.activity === 'analysis');
  check(analysis && analysis.seconds >= 3 && analysis.category === 'analysis', `free analysis time recorded (${analysis?.seconds}s)`);
  check(Boolean(d.tracking_since), 'tracking has started');

  // switching activity ends the stretch: the dashboard gets its own
  await page.click('#view-dashboard');
  for (let i = 0; i < 3; i++) {
    await page.mouse.move(600 + i * 10, 500);
    await page.keyboard.press('Shift');
    await page.waitForTimeout(1000);
  }
  await page.click('#view-board');
  await page.waitForTimeout(1500);
  d = await rows(page);
  check(d.rows.some((r) => r.activity === 'dashboard' && r.category === 'openings' && r.seconds >= 2), 'the dashboard stretch was sent when it ended');

  // a hidden page isn't counted
  const before = await page.evaluate(() => mpct.timeTracking.tracker.current.seconds);
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await page.waitForTimeout(2500);
  const after = await page.evaluate(() => mpct.timeTracking.tracker.current.seconds);
  check(after - before < 1.1, `nothing counted while hidden (${(after - before).toFixed(1)}s)`);
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'visible' });
  });

  // the Stats tab: some older days and other categories
  await page.evaluate(async () => {
    const day = (n) => new Date(Date.now() - n * 86400000).toISOString();
    const post = (b) => fetch('/api/time', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b) });
    await post({ key: 'seed-0001-tactics', category: 'tactics', activity: 'woodpecker', detail: 'The Woodpecker Method', started_at: day(2), seconds: 1800 });
    await post({ key: 'seed-0002-endgames', category: 'endgames', activity: 'endgame-drill', detail: 'lucena', started_at: day(3), seconds: 900 });
    await post({ key: 'seed-0003-openings', category: 'openings', activity: 'opening-training', detail: 'Italian', started_at: day(20), seconds: 3600 });
  });
  await page.click('#view-stats');
  await page.waitForSelector('.st-split');
  check((await page.evaluate(() => mpct.currentActivity())) === null, 'the Stats tab is not counted');
  await page.click('.tr-chip-btn[data-period="week"]');
  const legend = async (cat) => page.textContent(`.st-legend li[data-category="${cat}"] .st-legend-time`);
  check((await legend('tactics')) === '30m' && (await legend('endgames')) === '15m', '7 days: Woodpecker 30m, endgame drills 15m');
  check((await legend('openings')) !== '1h 00m', '7 days leaves out the opening training 20 days ago');
  await page.click('.tr-chip-btn[data-period="month"]');
  check((await legend('openings')).startsWith('1h 0'), '30 days includes it');
  check((await page.textContent('.st-act[data-activity="endgame-drill"] .st-act-details')).includes('Lucena'), 'endgame drills named in the breakdown');
  check((await page.locator('.st-bar-seg').count()) >= 4, 'the share bar has a segment per category used');
  check((await page.locator('.st-col').count()) === 30, '30 days in the chart');
  await page.hover('.st-col.today');
  check((await page.textContent('.st-tip')).includes('Analysis'), 'hovering today shows its split');
  await page.click('.st-table summary');
  check((await page.locator('.st-tbl tr').count()) >= 4, 'the chart as a table');
  await page.click('.tr-chip-btn[data-period="today"]');
  await page.reload();
  await page.waitForSelector('.st-split');
  check((await page.getAttribute('.tr-chip-btn[data-period="today"]', 'aria-pressed')) === 'true', 'the period is remembered');

  // ---- recall by stage --------------------------------------------------------------
  check((await page.textContent('#st-recall')).includes('No due reviews'), 'recall: empty until lines are reviewed');
  const db = (process.env.MPCT_DB || '').replace('+psycopg', '');
  if (!db) throw new Error('Set MPCT_DB to seed review history');
  // stage 5: 40 due, 39 right (could wait longer); stage 2: 30 due, 24 right (too long);
  // stage 1: 5 (too few); 1 new line; 3 relearning (2 right); 2 early; stage 3 once, 120 days ago
  execFileSync('psql', [db, '-q', '-v', 'ON_ERROR_STOP=1', '-c', `
    INSERT INTO repertoires (name) VALUES ('Recall');
    INSERT INTO openings (repertoire_id, name, color) SELECT id, 'Caro', 'black' FROM repertoires WHERE name = 'Recall';
    INSERT INTO lines (opening_id) SELECT id FROM openings WHERE name = 'Caro';
    INSERT INTO line_reviews (line_id, reviewed_at, correct, stage_before, streak, kind)
    SELECT l.id, now() - make_interval(days => v.ago) - make_interval(mins => g), g > v.wrong, v.stage, v.stage, v.kind
    FROM lines l JOIN openings o ON o.id = l.opening_id AND o.name = 'Caro'
    CROSS JOIN (VALUES (5, 40, 1, 'due', 2), (2, 30, 6, 'due', 3), (1, 5, 0, 'due', 4), (0, 1, 0, 'due', 5),
                       (2, 3, 1, 'relearn', 6), (3, 2, 0, 'early', 7), (3, 1, 0, 'due', 120)) AS v(stage, n, wrong, kind, ago)
    CROSS JOIN LATERAL generate_series(1, v.n) g;`]);
  await page.click('#view-board');
  await page.click('#view-stats');
  await page.waitForSelector('.st-rc-row');
  await page.click('.tr-chip-btn[data-recall="all"]');
  await page.waitForSelector('.st-rc-row[data-stage="5"]');
  const rc = async (stage, sel) => (await page.textContent(`.st-rc-row[data-stage="${stage}"] ${sel}`)).trim();
  // the seeded line has no moves, so its target is for 1-move lines (95-98%)
  check((await rc(5, '.st-rc-pct')) === '98%' && (await rc(5, '.st-rc-verdict')).startsWith('About right'), 'stage 5 at 98%: about right for short lines');
  check((await rc(2, '.st-rc-pct')) === '80%' && (await rc(2, '.st-rc-verdict')).startsWith('Wait may be too long'), 'stage 2 at 80%: wait too long');
  check((await rc(5, '.st-rc-verdict')).includes('aim 95%–98%'), 'the target is shown: ' + (await rc(5, '.st-rc-verdict')));
  check((await rc(1, '.st-rc-verdict')).startsWith('Too few'), 'stage 1 with 5 reviews: too few to tell');
  check((await rc(0, '.st-rc-verdict')).startsWith('First go'), 'stage 0 is the first go at new lines');
  check((await rc(3, '.st-rc-rate')).includes('1/1'), 'all time includes the old stage 3 review');
  const note = await page.textContent('#st-recall .st-note');
  check(note.includes('67% right (2/3)') && note.includes('2 early reviews'), 'relearning and early reviews summarised: ' + note);
  await page.click('.tr-chip-btn[data-recall="90"]');
  await page.waitForFunction(() => document.querySelector('.tr-chip-btn[data-recall="90"]')?.getAttribute('aria-pressed') === 'true');
  check((await rc(3, '.st-rc-pct')) === '–', '90 days leaves the old review out');
  check((await page.locator('#st-recall .st-tbl tr').count()) === 8, 'recall as a table: a row per stage');
  // by opening
  const opts = await page.$$eval('#st-recall-opening option', (o) => o.map((x) => x.textContent));
  check(JSON.stringify(opts) === '["All openings","Caro"]', 'opening picker: ' + JSON.stringify(opts));
  await page.selectOption('#st-recall-opening', { label: 'Caro' });
  await page.waitForFunction(() => document.querySelector('#st-recall-opening')?.value !== '');
  check((await rc(5, '.st-rc-pct')) === '98%', 'Caro on its own: the same reviews');
  if (SHOTS) await page.locator('#st-recall').screenshot({ path: `${SHOTS}/recall-opening.png` });
  await page.selectOption('#st-recall-opening', '');
  await page.waitForFunction(() => document.querySelector('#st-recall-opening')?.value === '');
  await page.waitForTimeout(300);
  if (SHOTS) await page.locator('#st-recall').screenshot({ path: `${SHOTS}/recall.png` });
  await page.setViewportSize({ width: 390, height: 900 });
  if (SHOTS) await page.locator('#st-recall').screenshot({ path: `${SHOTS}/recall-phone.png` });
  check(await page.evaluate(() => document.documentElement.scrollWidth <= 392), 'recall fits a 390 px phone');
  await page.setViewportSize({ width: 1280, height: 1000 });

  // training locks the tabs, Stats included
  await page.click('#view-board');
  check(!(await page.isDisabled('#view-stats')), 'Stats tab enabled normally');

  check(errors.length === 0, `no page errors ${errors.join(' | ')}`);
  await browser.close();
})();
