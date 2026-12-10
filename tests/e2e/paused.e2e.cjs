// Browser checks for paused lines and repertoire checks. Needs a server with an EMPTY database.
// Usage: MPCT_URL=http://localhost:8010/ node tests/e2e/paused.e2e.cjs
const { chromium } = require('playwright');

const URL = process.env.MPCT_URL || 'http://localhost:8010/';
const SHOTS = process.env.MPCT_SHOTS;
const errors = [];
const check = (cond, msg) => {
  console.log((cond ? 'PASS ' : 'FAIL ') + msg);
  if (!cond) process.exitCode = 1;
};
const settle = (p, ms = 500) => p.waitForTimeout(ms);
const explorer = (p) =>
  p.$$eval('#explorer .explorer-move', (els) =>
    els.map((e) => ({ san: e.querySelector('.san').textContent, count: e.querySelector('.count').textContent, paused: e.classList.contains('paused') })),
  );
const toastText = (p) => p.$$eval('.toast', (els) => els.map((e) => e.textContent).join(' | '));
const clickSan = async (p, san) => {
  await p.click(`#explorer .explorer-move:has(.san:text-is("${san}"))`);
  await settle(p, 500);
};
const dialogButton = (p, label) => p.click(`dialog[open] button:text-is("${label}")`);
const api = (p, method, url, body) =>
  p.evaluate(
    async ([method, url, body]) =>
      fetch(url, { method, headers: body ? { 'Content-Type': 'application/json' } : {}, body: body ? JSON.stringify(body) : undefined }).then((r) => r.json()),
    [method, url, body],
  );

const RUY = ['e2e4', 'e7e5', 'g1f3', 'b8c6', 'f1b5'];
const SICILIAN = ['e2e4', 'c7c5', 'g1f3', 'd7d6', 'd2d4'];
const ITALIAN = ['e2e4', 'e7e5', 'g1f3', 'b8c6', 'f1c4'];

(async () => {
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  await page.goto(URL);
  await page.evaluate(() => localStorage.clear());
  const rep = await api(page, 'POST', '/api/repertoires', { name: 'Main' });
  const open = await api(page, 'POST', `/api/repertoires/${rep.id}/openings`, { name: 'Open Games', color: 'white' });
  const ital = await api(page, 'POST', `/api/repertoires/${rep.id}/openings`, { name: 'Italian', color: 'white' });
  const ruyId = (await api(page, 'POST', `/api/openings/${open.id}/lines`, { moves: RUY })).line_id;
  await api(page, 'POST', `/api/openings/${open.id}/lines`, { moves: SICILIAN });
  await page.reload();
  await settle(page, 900);
  await page.selectOption('#opening-select', String(open.id));
  await settle(page, 700);

  // ---- board: pause the Sicilian branch -------------------------------------------
  check((await page.textContent('#line-pause')) === 'Pause line', 'Pause line button at the start');
  await clickSan(page, 'e4');
  await clickSan(page, 'c5');
  await page.click('#line-pause');
  await settle(page, 300);
  check((await page.textContent('dialog[open] h2')) === 'Pause 1 line?', 'pause asks first');
  await page.click('dialog[open] button[type=submit]');
  await settle(page, 800);
  check((await toastText(page)).includes('Paused 1 line'), 'toast after pausing');
  check((await page.textContent('#line-pause')) === 'Resume line', 'button offers Resume in the paused branch');
  check((await page.textContent('#opening-info')).includes('1 paused'), 'opening info counts paused lines');
  check((await page.textContent('#train-due')) === 'Train due (1)', 'paused line no longer due');
  await page.click('#nav-back');
  await settle(page, 700);
  const after_e4 = await explorer(page);
  const c5 = after_e4.find((m) => m.san === 'c5');
  check(c5?.paused && c5.count === 'paused · 1 line', `paused move greyed in the explorer (${JSON.stringify(after_e4)})`);
  check(after_e4.find((m) => m.san === 'e5')?.paused === false, 'live move not greyed');
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/paused-board.png` });

  // ---- dashboard: paused card and Lines › Paused ----------------------------------
  await page.click('#view-dashboard');
  await page.click('#dash-tab-overview');
  await settle(page, 1000);
  check(!(await page.isHidden('#paused-card')), 'Paused branches card shown');
  check((await page.textContent('#paused-list')).includes('1.e4 c5'), 'paused branch named by its moves');
  check((await page.textContent('#checks-status')).startsWith('All clear'), 'no conflicts yet');
  await page.click('#dash-tab-lines');
  await settle(page, 300);
  check((await page.$$('#dash-lines .dash-line')).length === 1, 'All lines leaves the paused line out');
  await page.selectOption('#dash-filter', 'paused');
  await settle(page, 300);
  const pausedRows = await page.$$eval('#dash-lines .dash-line', (els) => els.map((e) => e.textContent));
  check(pausedRows.length === 1 && pausedRows[0].includes('Paused') && pausedRows[0].includes('Resume'), 'Show › Paused lists it with Resume');
  await page.selectOption('#dash-filter', 'all');

  // ---- a conflict across openings: Repertoire checks ---------------------------------
  const added = await api(page, 'POST', `/api/openings/${ital.id}/lines`, { moves: ITALIAN });
  check(added.conflicts.length === 1, 'adding the Italian reports a conflict');
  await page.click('#view-board');
  await settle(page, 300);
  await page.click('#view-dashboard'); // the dashboard reloads when shown
  await page.click('#dash-tab-overview');
  await settle(page, 1000);
  const checks = await page.$$eval('#checks-list li', (els) => els.map((e) => e.textContent));
  check(checks.length === 1 && checks[0].includes('Bb5 (Open Games, 1 line)') && checks[0].includes('Bc4 (Italian, 1 line)'), `conflict listed (${checks})`);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/paused-dashboard.png` });
  await page.click('#checks-list button:text-is("Keep Bb5")');
  await settle(page, 1200);
  check((await page.textContent('#checks-status')).startsWith('All clear'), 'keeping Bb5 settles it');
  const italLines = await api(page, 'GET', `/api/openings/${ital.id}/lines`);
  check(italLines[0].paused === true, 'the Italian line was paused');

  // ---- resuming the Italian clashes: Swap ---------------------------------------------
  await page.selectOption('#dash-opening', String(ital.id));
  await settle(page, 1200);
  await page.click('#paused-list button:text-is("Resume")');
  await settle(page, 400);
  check((await page.textContent('dialog[open] h2')) === 'Two moves in the same position', 'resume warns about the clash');
  check((await page.textContent('dialog[open] .modal-message')).includes('Bb5 (Open Games, 1 line) or Bc4 (Italian, 1 line)'), 'clash described');
  await dialogButton(page, 'Swap');
  await settle(page, 1200);
  check((await toastText(page)).includes('paused 1 other line'), 'swap toast');
  const ruy = (await api(page, 'GET', `/api/openings/${open.id}/lines`)).find((l) => l.id === ruyId);
  check(ruy.paused === true, 'the Ruy was paused in its place');
  check((await api(page, 'GET', `/api/openings/${ital.id}/lines`))[0].paused === false, 'the Italian is live');

  // ---- board: adding a clashing line offers to use the new move ------------------------
  await page.selectOption('#dash-opening', String(open.id));
  await settle(page, 600);
  await page.click('#view-board');
  await settle(page, 600);
  await page.click('#nav-start');
  await settle(page, 500);
  // Play 1.e4 e5 2.Nf3 Nc6 3.d4 through the explorer path of the (paused) Ruy then the board
  await clickSan(page, 'e4');
  await clickSan(page, 'e5');
  await clickSan(page, 'Nf3');
  await clickSan(page, 'Nc6');
  await page.evaluate(() => mpct.playMove?.('d2d4'));
  await settle(page, 300);
  if ((await page.evaluate(() => mpct.game.ply)) !== 5) {
    // fall back on clicking the board
    const box = await page.locator('cg-board').boundingBox();
    const sq = (s) => ({ x: box.x + (s.charCodeAt(0) - 97 + 0.5) * (box.width / 8), y: box.y + (8 - Number(s[1]) + 0.5) * (box.width / 8) });
    await page.mouse.click(sq('d2').x, sq('d2').y);
    await page.mouse.click(sq('d4').x, sq('d4').y);
    await settle(page, 400);
  }
  check((await page.evaluate(() => mpct.game.ply)) === 5, 'played 3.d4');
  await page.click('#line-add');
  await settle(page, 600);
  check((await page.textContent('dialog[open] h2')) === 'Two moves in the same position', 'adding 3.d4 warns: the Italian plays Bc4');
  await dialogButton(page, 'Use the new move');
  await settle(page, 1000);
  check((await api(page, 'GET', `/api/openings/${ital.id}/lines`))[0].paused === true, 'Italian paused for the new move');
  check((await api(page, 'GET', `/api/repertoires/${rep.id}/conflicts`)).length === 0, 'no conflicts left');

  // ---- resume from the board -----------------------------------------------------------
  await page.click('#nav-start');
  await settle(page, 400);
  await clickSan(page, 'e4');
  await clickSan(page, 'c5');
  check((await page.textContent('#line-pause')) === 'Resume line', 'Resume line in the paused Sicilian');
  await page.click('#line-pause');
  await settle(page, 1000);
  check((await toastText(page)).includes('Resumed 1 line, due today'), 'resumed from the board (no clash, no dialog)');
  check((await page.textContent('#line-pause')) === 'Pause line', 'button back to Pause');

  check(errors.length === 0, `no console/page errors ${JSON.stringify(errors)}`);
  await browser.close();
})();
