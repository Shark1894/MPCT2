// Browser checks for the deviation drill and Dashboard › Deviations (real engine).
// Needs a server with an EMPTY database.
// Usage: MPCT_URL=http://localhost:8010/ MPCT_DB=postgresql://postgres@localhost:5432/mpct_e2e node tests/e2e/devdrill.e2e.cjs
const { execFileSync } = require('child_process');
const { chromium } = require('playwright');

const URL = process.env.MPCT_URL || 'http://localhost:8010/';
const SHOTS = process.env.MPCT_SHOTS;
const DB = (process.env.MPCT_DB || '').replace('+psycopg', '');
const errors = [];
const check = (cond, msg) => {
  console.log((cond ? 'PASS ' : 'FAIL ') + msg);
  if (!cond) process.exitCode = 1;
};
const sql = (q) => execFileSync('psql', [DB, '-tAc', q]).toString().trim();

function sq(box, s, flipped) {
  const f = s.charCodeAt(0) - 97, r = Number(s[1]) - 1, z = box.width / 8;
  const col = flipped ? 7 - f : f, row = flipped ? r : 7 - r;
  return { x: box.x + (col + 0.5) * z, y: box.y + (row + 0.5) * z };
}
async function move(page, uci) {
  const box = await page.locator('cg-board').boundingBox();
  const flipped = (await page.evaluate(() => mpct.board.orientation())) === 'black';
  const a = sq(box, uci.slice(0, 2), flipped), b = sq(box, uci.slice(2, 4), flipped);
  await page.mouse.click(a.x, a.y);
  await page.mouse.click(b.x, b.y);
  await page.waitForTimeout(150);
}
const waitTurn = (page) => page.waitForFunction(() => mpct.devDrill.canMove(), null, { timeout: 60000 });
const waitEnd = (page) => page.waitForSelector('#devdrill-end:not([hidden])', { timeout: 60000 });
const sans = (page) => page.evaluate(() => mpct.game.moves.slice(0, mpct.game.ply).map((m) => m.san));
const text = (page, sel) => page.textContent(sel);

async function start(page, count, rng) {
  await page.evaluate((r) => (mpct.devDrill.rng = () => r), rng);
  await page.click('#train-devdrill');
  await page.waitForSelector('dialog[open]');
  await page.selectOption('dialog select[name=count]', String(count));
  await page.click('dialog button[type=submit]');
}

(async () => {
  if (!DB) throw new Error('Set MPCT_DB');
  const browser = await chromium.launch(process.env.CHROME ? { executablePath: process.env.CHROME } : {});
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  page.on('pageerror', (e) => errors.push(String(e)));
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
  await page.goto(URL);
  await page.evaluate(() => localStorage.clear());
  const ids = await page.evaluate(async () => {
    const post = (url, body) =>
      fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }).then((r) => r.json());
    const rep = await post('/api/repertoires', { name: 'Main' });
    const o = await post(`/api/repertoires/${rep.id}/openings`, { name: 'Caro', color: 'black' });
    const l = await post(`/api/openings/${o.id}/lines`, { moves: ['e2e4', 'c7c6', 'd2d4', 'd7d5', 'e4e5', 'c8f5', 'g1f3', 'e7e6'] });
    return { opening: o.id, line: l.line_id };
  });
  await page.reload();
  await page.waitForTimeout(700);
  check((await text(page, '#train-devdrill')) === 'Deviation drill' && (await page.isEnabled('#train-devdrill')), 'Deviation drill button next to Position drill');

  // ---- a game with a deviation at White's 2nd move (forced by the test's rng) -------------------
  await start(page, 5, 0.1);
  await waitTurn(page);
  check(await page.isVisible('#devdrill'), 'drill panel shown');
  check((await text(page, '#devdrill-progress')) === 'Game 1 of 1', 'progress: game 1 of 1');
  check((await sans(page)).join(' ') === 'e4', '1.e4 played');
  await move(page, 'c7c6');
  await waitTurn(page);
  const after = await sans(page);
  check(after.length === 3 && after[2] !== 'd4', `they deviated at move 2: ${after.join(' ')}`);
  check(await page.evaluate(() => Boolean(mpct.devDrill.current.g.deviated)), 'the game knows it deviated');
  // reply with your usual ...d5 if legal, else something sensible
  const legal = await page.evaluate(() => mpct.game.legalMoves().map((m) => m.from + m.to));
  await move(page, legal.includes('d7d5') ? 'd7d5' : legal[0]);
  await waitEnd(page);
  const res = await text(page, '#devdrill-result');
  check(/^(✓ Spotted|✓ Same move works|✗ Autopilot|✗ )/.test(res) && res.includes('instead of d4') || res.includes('not d4') || res.includes('wasn’t d4'), 'verdict on the reply: ' + res);
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/devdrill-result.png` });
  const item = await page.evaluate((o) => fetch(`/api/openings/${o}/deviations`).then((r) => r.json()), ids.opening);
  check(item.items.length === 1 && item.items[0].book_san === 'd4' && item.items[0].usual_san === 'd5', 'deviation saved with the book move and your usual reply');
  check(sql("SELECT kind FROM line_reviews ORDER BY id DESC LIMIT 1") === 'partial', 'your book moves saved as a partial line review');
  await page.click('#devdrill-next'); // Finish
  await page.waitForSelector('#devdrill-summary:not([hidden])');
  check((await text(page, '#devdrill-summary-text')).startsWith('1 game, 1 deviation'), 'summary: ' + (await text(page, '#devdrill-summary-text')));
  await page.click('#devdrill-done');

  // ---- no deviation; a mistake in your own line counts -------------------------------------------
  await start(page, 5, 0.9);
  await waitTurn(page);
  await move(page, 'e7e6'); // not your line
  check((await text(page, '#devdrill-message')).includes('Not your line: you play c6'), 'a wrong book move: told the move');
  check((await page.evaluate(() => mpct.board.cg.state.drawable.autoShapes.length)) > 0, 'and shown');
  await move(page, 'c7c6');
  for (const u of ['d7d5', 'c8f5', 'e7e6']) {
    await waitTurn(page);
    await move(page, u);
  }
  await waitEnd(page);
  const res2 = await text(page, '#devdrill-result');
  check(res2.includes('No deviation') && res2.includes('1 mistake in your line'), 'no deviation, the mistake counted: ' + res2);
  check(sql("SELECT kind || ':' || mistakes FROM line_reviews ORDER BY id DESC LIMIT 1") === 'partial:1', 'partial review with the mistake');
  await page.click('#devdrill-next');
  await page.click('#devdrill-done');

  // ---- a missed deviation comes back for review ---------------------------------------------------
  sql("UPDATE deviation_items SET verdict = 'autopilot', next_review_on = current_date");
  await page.reload();
  await page.waitForTimeout(700);
  check((await text(page, '#train-devdrill')) === 'Deviation drill (1 due)', 'the button shows the review due');
  await start(page, 5, 0.9);
  await waitTurn(page);
  check((await text(page, '#devdrill-progress')).startsWith('Review 1 of 1'), 'the review comes first');
  check((await text(page, '#devdrill-message')).includes('They’ve just played'), 'set up at the deviation');
  const legal2 = await page.evaluate(() => mpct.game.legalMoves().map((m) => m.from + m.to));
  await move(page, legal2.includes('d7d5') ? 'd7d5' : legal2[0]);
  await waitEnd(page);
  const reviewed = await page.evaluate((o) => fetch(`/api/openings/${o}/deviations`).then((r) => r.json()), ids.opening);
  check(reviewed.items[0].reviews === 1, 'the review is recorded');
  await page.click('#devdrill-stop');

  // ---- Dashboard › Deviations ----------------------------------------------------------------------
  await page.click('#view-dashboard');
  await page.click('#dash-tab-deviations');
  await page.waitForSelector('.dev-item');
  check((await page.locator('.dev-item').count()) === 1, 'the deviation is listed');
  check((await text(page, '.dev-item .pp-wrong')).includes('Your line has d4 here'), 'with the book move');
  check((await text(page, '#alt-status')).includes('Nothing yet'), 'no alternatives yet');
  if (SHOTS) await page.locator('#dash-pane-deviations').screenshot({ path: `${SHOTS}/deviations-tab.png` });
  await page.click('.dev-item button:text-matches("^Add .* to repertoire$")');
  await page.waitForSelector('dialog[open]');
  await page.click('dialog button:text("Add line")');
  await page.waitForFunction(() => /in your repertoire now/.test(document.querySelector('.dev-item .pp-meta')?.textContent ?? ''), null, { timeout: 5000 });
  const lines = await page.evaluate((o) => fetch(`/api/openings/${o}/lines`).then((r) => r.json()), ids.opening);
  check(lines.length === 2, 'added as a second line');
  await page.click('.dev-item button:text("Remove")');
  await page.waitForFunction(() => document.querySelectorAll('.dev-item').length === 0);
  check(true, 'removed from the list');

  // ---- moves you keep playing instead (seeded: three good ...e6 tries for ...c6) ----------------------
  await page.evaluate(async (line) => {
    for (let i = 0; i < 3; i++) {
      await fetch(`/api/lines/${line}/reviews`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ attempts: [{ ply: 2, uci: 'e7e6', loss: 2.5 }, { ply: 2, uci: 'c7c6' }, { ply: 4, uci: 'd7d5' }, { ply: 6, uci: 'c8f5' }, { ply: 8, uci: 'e7e6' }] }),
      });
    }
  }, ids.line);
  await page.click('#dash-tab-overview');
  await page.click('#dash-tab-deviations');
  await page.waitForSelector('.alt-item');
  check((await text(page, '.alt-item .pp-path')).trim() === '1.e4 1...e6' || (await text(page, '.alt-item .pp-path')).includes('e6'), 'the alternative is listed: ' + (await text(page, '.alt-item .pp-path')));
  check(/Instead of c6: [34] times/.test(await text(page, '.alt-item .pp-wrong')), 'with how often (the drill’s ...e6 counted too): ' + (await text(page, '.alt-item .pp-wrong')));
  if (SHOTS) await page.locator('.alt-card').screenshot({ path: `${SHOTS}/alternatives.png` });
  await page.click('.alt-item button:text("Keep mine")');
  await page.waitForFunction(() => document.querySelectorAll('.alt-item').length === 0);
  check(true, 'Keep mine hides it');

  check(errors.length === 0, `no page errors ${errors.join(' | ')}`);
  await browser.close();
})();
