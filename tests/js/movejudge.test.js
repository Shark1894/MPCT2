import { test } from 'node:test';
import assert from 'node:assert/strict';
import { GOOD_LOSS, afterMove, isGood, judge, sanOf } from '../../web/js/move-judge.js';

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

test('judge: loss against the best for the side to move', () => {
  const lines = [
    { score: { cp: 40 }, pv: ['e2e4'] },
    { score: { cp: 30 }, pv: ['d2d4'] },
    { score: { cp: -150 }, pv: ['g2g4'] },
  ];
  const j = judge(lines, 'd2d4', 'white');
  assert.equal(j.best.uci, 'e2e4');
  assert.ok(j.loss > 0 && j.loss < GOOD_LOSS);
  assert.ok(judge(lines, 'g2g4', 'white').loss > 15);
  assert.equal(judge(lines, 'e2e4', 'white').loss, 0);
  assert.equal(judge(lines, 'a2a3', 'white'), null); // not among the lines, no score after
  assert.ok(judge(lines, 'a2a3', 'white', { cp: 0 }).loss > 0);
  // Black's view: White-POV scores are flipped
  const black = [{ score: { cp: -20 }, pv: ['e7e5'] }, { score: { cp: 200 }, pv: ['f7f6'] }];
  assert.ok(judge(black, 'f7f6', 'black').loss > 15);
  assert.equal(judge([], 'e2e4', 'white'), null);
});

test('good means under 5%', () => {
  assert.ok(isGood(4.9));
  assert.ok(!isGood(5));
  assert.ok(!isGood(null));
});

test('afterMove and sanOf', () => {
  assert.equal(sanOf(START, 'g1f3'), 'Nf3');
  assert.equal(afterMove(START, 'e2e5'), null);
  assert.ok(afterMove(START, 'e2e4').fen.startsWith('rnbqkbnr/pppppppp/8/8/4P3'));
});
