// Browser checks for training: transposing into another line, and "good move, but not your line"
// (real engine). Needs a server with an EMPTY database.
// Usage: MPCT_URL=http://localhost:8010/ MPCT_DB=postgresql://postgres@localhost:5432/mpct_e2e node tests/e2e/transposetrain.e2e.cjs
const { chromium } = require('playwright');

const URL = process.env.MPCT_URL || 'http://localhost:8010/';
const SHOTS = process.env.MPCT_SHOTS;
const errors = [];
const check = (cond, msg) => {
  console.log((cond ? 'PASS ' : 'FAIL ') + msg);
  if (!cond) process.exitCode = 1;
};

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
const waitUserTurn = (page) => page.waitForFunction(() => mpct.trainer.canMove(), null, { timeout: 8000 });
const waitLineEnd = (page) => page.waitForSelector('#train-end:not([hidden])[data-saved]', { timeout: 10000 });
const sans = (page) => page.evaluate(() => mpct.game.moves.slice(0, mpct.game.ply).map((m) => m.san).join(' '));
const text = (page, sel) => page.textContent(sel);
const api = (page, url) => page.evaluate((u) => fetch(u).then((r) => r.json()), url);

(async () => {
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
    const qgd = await post(`/api/repertoires/${rep.id}/openings`, { name: 'QGD', color: 'white' });
    const a = await post(`/api/openings/${qgd.id}/lines`, { moves: ['d2d4', 'd7d5', 'c2c4', 'e7e6', 'b1c3', 'g8f6', 'c1g5'] });
    const nf3 = await post(`/api/repertoires/${rep.id}/openings`, { name: 'Nf3 lines', color: 'white' });
    const b = await post(`/api/openings/${nf3.id}/lines`, { moves: ['d2d4', 'd7d5', 'g1f3', 'e7e6', 'c2c4', 'g8f6', 'b1c3'] });
    const ruy = await post(`/api/repertoires/${rep.id}/openings`, { name: 'Ruy', color: 'white' });
    const c = await post(`/api/openings/${ruy.id}/lines`, { moves: ['e2e4', 'e7e5', 'g1f3', 'b8c6', 'f1b5'] });
    return { qgd: qgd.id, a: a.line_id, nf3: nf3.id, b: b.line_id, ruy: ruy.id, c: c.line_id };
  });
  await page.reload();
  await page.waitForTimeout(600);

  // ---- transposition: 3.Nf3 instead of 3.Nc3 reaches the Nf3 line ----------------------
  await page.selectOption('#opening-select', { label: 'QGD' });
  await page.waitForTimeout(400);
  await page.click('#train-due');
  await waitUserTurn(page);
  await move(page, 'd2d4');
  await waitUserTurn(page);
  await move(page, 'c2c4');
  await waitUserTurn(page);
  check((await sans(page)) === 'd4 d5 c4 e6', 'line A played up to 2...e6');
  await move(page, 'g1f3'); // not this line's move, but it transposes
  await waitUserTurn(page);
  check((await sans(page)) === 'd4 d5 c4 e6 Nf3 Nf6', 'carried on silently in the other line (3...Nf6)');
  check(!(await text(page, '#train-message')).includes('Not the repertoire'), 'no mistake message');
  await move(page, 'b1c3');
  await waitLineEnd(page);
  const res = await text(page, '#train-result');
  check(res.includes('transposed into another of your lines') && res.includes('try it again'), 'end card says it transposed: ' + res);
  check(await page.isHidden('#train-where-text'), 'where is hidden until asked');
  await page.click('#train-where');
  const where = await text(page, '#train-where-text');
  check(where.includes('3.Nf3') && where.includes('Nc3') && where.includes('Nf3 lines'), 'Show where names the move and the line: ' + where);
  check((await text(page, '#train-next')) === 'Try this line again' && (await page.isHidden('#train-retry')), 'next button retries the line');
  if (SHOTS) await page.screenshot({ path: `${SHOTS}/transposed.png` });
  const dueA = (await api(page, `/api/openings/${ids.qgd}/training`)).lines.map((l) => l.id);
  check(dueA.includes(ids.a), 'line A still due (the attempt was neutral)');
  const dueB = (await api(page, `/api/openings/${ids.nf3}/training`)).lines.map((l) => [l.id, l.streak]);
  check(JSON.stringify(dueB) === JSON.stringify([[ids.b, 0]]), 'line B unchanged by a clean partial run: ' + JSON.stringify(dueB));

  // retry: transposing again is a miss and shows the move
  await page.click('#train-next');
  await waitUserTurn(page);
  check((await text(page, '#train-progress')).includes('again after a transposition'), 'progress says it’s the retry after a transposition');
  await move(page, 'd2d4');
  await waitUserTurn(page);
  await move(page, 'c2c4');
  await waitUserTurn(page);
  await move(page, 'g1f3');
  await page.waitForFunction(() => /transposes into another of your lines again/.test(document.querySelector('#train-message').textContent), null, { timeout: 5000 });
  check((await sans(page)) === 'd4 d5 c4 e6', 'the second transposition is snapped back');
  check((await page.evaluate(() => mpct.board.cg.state.drawable.autoShapes.length)) > 0, 'the move is shown');
  await move(page, 'b1c3');
  await waitUserTurn(page);
  await move(page, 'c1g5');
  await waitLineEnd(page);
  check((await text(page, '#train-result')).includes('1 mistake'), 'the retry counts the miss on line A');

  // ---- good move, but not your line (real engine): 3.Bc4 instead of 3.Bb5 ----------------
  await page.click('#train-next'); // finish
  await page.click('#train-done').catch(() => {});
  await page.selectOption('#opening-select', { label: 'Ruy' });
  await page.waitForTimeout(400);
  await page.click('#train-due');
  await waitUserTurn(page);
  await move(page, 'e2e4');
  await waitUserTurn(page);
  await move(page, 'g1f3');
  await waitUserTurn(page);
  await move(page, 'f1c4');
  await page.waitForFunction(() => /Good move \(within 5% of the best\), but not your line/.test(document.querySelector('#train-message').textContent), null, { timeout: 15000 }).catch(() => {});
  const msg = await text(page, '#train-message');
  check(msg.includes('Good move') && msg.includes('not your line'), 'Bc4 is good but not the line: ' + msg);
  await move(page, 'f1b5');
  await waitLineEnd(page);
  check((await text(page, '#train-result')).includes('1 mistake'), 'still counts as a mistake');
  if (process.env.MPCT_DB) {
    const out = require('child_process')
      .execFileSync('psql', [process.env.MPCT_DB.replace('+psycopg', ''), '-tAc', "SELECT played_uci || ':' || coalesce(round(loss::numeric, 1)::text, 'null') FROM move_attempts WHERE NOT correct AND played_uci = 'f1c4'"])
      .toString()
      .trim();
    check(/^f1c4:\d/.test(out) && Number(out.split(':')[1]) < 5, 'the engine’s loss is saved with the try: ' + out);
  }

  check(errors.length === 0, `no page errors ${errors.join(' | ')}`);
  await browser.close();
})();
