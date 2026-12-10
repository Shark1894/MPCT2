import { test } from 'node:test';
import assert from 'node:assert/strict';

import { branchName, conflictWhere, daysAgo, describeConflict, describeConflicts, pauseButtonLabel } from '../../web/js/paused-core.js';

const conflict = (path = ['e4', 'e5', 'Nf3', 'Nc6']) => ({
  path,
  moves: [
    { san: 'Bb5', lines: 2, openings: [{ id: 1, name: 'Open Games' }] },
    { san: 'Bc4', lines: 1, openings: [{ id: 2, name: 'Italian' }] },
  ],
});

test('conflict wording', () => {
  assert.equal(describeConflict(conflict()), 'After 1.e4 e5 2.Nf3 Nc6: Bb5 (Open Games, 2 lines) or Bc4 (Italian, 1 line).');
  assert.equal(conflictWhere(conflict([])), 'at the start');
  assert.equal(describeConflict(conflict(['d4', 'd5', 'c4'])).slice(0, 26), 'After 1.d4 d5 2.c4: Bb5 (O');
});

test('long lists are cut short', () => {
  const text = describeConflicts([conflict(), conflict(), conflict(), conflict(), conflict()], 2);
  assert.equal(text.split('\n').length, 3);
  assert.match(text, /and 3 more/);
});

test('branch names and the pause button', () => {
  assert.equal(branchName({ path: ['e4', 'c5'] }), '1.e4 c5');
  assert.equal(branchName({ path: [] }), 'Whole opening');
  assert.deepEqual(pauseButtonLabel({ lines: 0, live: 0, paused: 0 }), { label: 'Pause line', action: null });
  assert.deepEqual(pauseButtonLabel({ lines: 3, live: 0, paused: 3 }), { label: 'Resume line', action: 'resume' });
  assert.deepEqual(pauseButtonLabel({ lines: 3, live: 1, paused: 2 }), { label: 'Pause line', action: 'pause' });
});

test('days ago', () => {
  assert.equal(daysAgo(0), 'today');
  assert.equal(daysAgo(1), 'yesterday');
  assert.equal(daysAgo(12), '12 days ago');
});
