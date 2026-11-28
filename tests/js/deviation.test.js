import { test } from 'node:test';
import assert from 'node:assert/strict';
import { DeviationGame, candidates, deviationPlies, epd, lineFens, pickDeviation, planGame, summaryText, verdict, verdictSentence } from '../../web/js/deviation-core.js';

const mv = (...ucis) => ucis.map((uci, i) => ({ ply: i + 1, uci, san: uci }));
const CARO = mv('e2e4', 'c7c6', 'd2d4', 'd7d5', 'e4e5', 'c8f5', 'g1f3', 'e7e6');

test('deviation plies: theirs, not their first move', () => {
  assert.deepEqual(deviationPlies(CARO, 'black'), [3, 5, 7]);
  assert.deepEqual(deviationPlies(CARO, 'white'), [4, 6, 8]);
});

test('plan: about half the games deviate, at one of their plies', () => {
  assert.equal(planGame(CARO, 'black', () => 0.9), null);
  assert.equal(planGame(CARO, 'black', () => 0.2), 3);
  const seq = [0.1, 0.99];
  assert.equal(planGame(CARO, 'black', () => seq.shift()), 7);
  assert.equal(planGame(mv('e2e4', 'c7c6'), 'black', () => 0), null); // too short
});

test('candidates: explorer first, plausible engine moves, never prepared or book', () => {
  const fens = lineFens(CARO);
  const fen = fens[4]; // before 3.e5, White to move
  const lines = [
    { score: { cp: 40 }, pv: ['e4e5'] },
    { score: { cp: 35 }, pv: ['b1c3'] },
    { score: { cp: 20 }, pv: ['e4d5'] },
    { score: { cp: -300 }, pv: ['g2g4'] },
  ];
  const c = candidates({ fen, lines, explorer: [{ uci: 'f2f3', share: 0.05 }, { uci: 'b1c3', share: 0.3 }], prepared: ['b1c3'], bookUci: 'e4e5' });
  assert.deepEqual(c.map((x) => [x.uci, x.source]), [['f2f3', 'explorer'], ['e4d5', 'engine']]);
  assert.equal(c[1].san, 'exd5');
});

test('pick favours traps', () => {
  const c = [{ uci: 'a', trap: false }, { uci: 'b', trap: true }];
  assert.equal(pickDeviation(c, () => 0.2).uci, 'a'); // weights 1 + 3: [0, 0.25) is a
  assert.equal(pickDeviation(c, () => 0.3).uci, 'b');
  assert.equal(pickDeviation([], () => 0), null);
});

test('verdicts', () => {
  assert.equal(verdict('c8f5', 'c8f5', 2), 'lucky');
  assert.equal(verdict('e7e6', 'c8f5', 2), 'spotted');
  assert.equal(verdict('c8f5', 'c8f5', 6), 'autopilot');
  assert.equal(verdict('g7g5', 'c8f5', 20), 'wrong');
  assert.equal(verdict('g7g5', null, 20), 'wrong');
  assert.match(verdictSentence('lucky', { deviationSan: 'Ne2', bookSan: 'Nf3', usualSan: 'Qxd5', replySan: 'Qxd5', bestSan: 'Qxd5', loss: 0 }), /^✓ Same move works: Ne2 instead of Nf3, and your usual Qxd5 is right here too \(the engine’s best\)\.$/);
  const s = verdictSentence('autopilot', { deviationSan: 'f3', bookSan: 'e5', usualSan: 'Bf5', replySan: 'Bf5', bestSan: 'e6', loss: 7.6 });
  assert.match(s, /Autopilot: they played f3, not e5, and your usual Bf5 gives away 8%/);
});

test('a game: book moves, a mistake, the deviation, the review', () => {
  const g = new DeviationGame({ id: 4, moves: CARO }, 'black', 5);
  assert.equal(g.theirTurn(), 'book');
  g.playBook(); // 1.e4
  assert.ok(g.isUserTurn());
  assert.deepEqual(g.tryBook('c7c5'), { ok: false });
  assert.deepEqual(g.tryBook('c7c6'), { ok: true });
  g.playBook(); // 2.d4
  assert.deepEqual(g.tryBook('d7d5'), { ok: true });
  assert.equal(g.theirTurn(), 'deviate');
  g.deviate({ uci: 'f2f3' });
  assert.ok(g.isUserTurn());
  assert.deepEqual(g.review(), { lineId: 4, attempts: [{ ply: 2, uci: 'c7c5' }, { ply: 2, uci: 'c7c6' }, { ply: 4, uci: 'd7d5' }], toPly: 4 });
});

test('another of your moves ends the game; no review without moves', () => {
  const g = new DeviationGame({ id: 4, moves: CARO }, 'black', null);
  assert.equal(g.review(), null);
  g.playBook();
  assert.deepEqual(g.tryBook('e7e6', ['c7c6', 'e7e6']), { ok: true, branch: true });
  assert.ok(g.over && g.offBranch);
  assert.equal(g.review(), null);
});

test('summary', () => {
  const t = summaryText([
    { type: 'review', verdict: 'spotted' },
    { type: 'deviation', verdict: 'spotted', mistakes: 1 },
    { type: 'deviation', verdict: 'autopilot', mistakes: 0 },
    { type: 'deviation', verdict: 'lucky', mistakes: 0 },
    { type: 'book', mistakes: 0 },
  ]);
  assert.equal(t, '1 review: 1 right. 4 games, 3 deviations: 1 spotted, 1 same move worked, 1 autopilot. 1 mistake in your own lines (they’ll come round again sooner).');
  assert.equal(epd('rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'), 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq -');
});
