import { test } from 'node:test';
import assert from 'node:assert/strict';
import { difficultyLabel, explainSchedule, fmtDays, historyRows, kindLabel, memorySummary, pct } from '../../web/js/memory-core.js';

test('days and percentages', () => {
  assert.equal(fmtDays(0.83), '0.8 days');
  assert.equal(fmtDays(1.02), '1 day');
  assert.equal(fmtDays(2.31), '2.3 days');
  assert.equal(fmtDays(14.6), '15 days');
  assert.equal(fmtDays(null), '—');
  assert.equal(pct(0.843), '84%');
  assert.equal(pct(null), '—');
  assert.equal(difficultyLabel(7.25), '7.3 / 10 (hard)');
  assert.equal(difficultyLabel(2), '2.0 / 10 (easy)');
});

test('end-of-line memory summary', () => {
  assert.equal(memorySummary(null), '');
  assert.equal(memorySummary({ stability: null }), '');
  assert.equal(memorySummary({ counted: true, correct: true, stability: 2.3, stability_before: null, recall_at_due: 0.9 }), 'Predicted recall at the next review: 90%.');
  assert.equal(memorySummary({ counted: true, correct: false, stability: 0.2, stability_before: null, recall_at_due: 1 }), 'A mistake cuts the memory back, so you’ll see it again today.');
  assert.equal(memorySummary({ counted: false, correct: true, stability: 4, recall_at_due: 0.78 }), 'Predicted recall at the next review: 78%.');
  const sameDay = memorySummary({ counted: true, correct: true, stability: 0.8, stability_before: 0.4, recall: 0.99, days_since: 0, recall_at_due: 0.88 });
  assert.match(sameDay, /^Predicted recall at the next review: 88%\. A same-day review only adds a little/);
  assert.match(memorySummary({ counted: true, correct: true, stability: 3, stability_before: 2.3, recall: 0.98, days_since: 1, recall_at_due: 0.8 }), /weren’t close to forgetting/);
  const normal = memorySummary({ counted: true, correct: true, stability: 1.3, stability_before: 0.7, recall: 0.81, days_since: 2, recall_at_due: 0.78 });
  assert.equal(normal, 'Predicted recall at the next review: 78%.');
  assert.doesNotMatch(normal, /lasts/);
});

test('history rows', () => {
  const rows = historyRows([
    { reviewed_at: '2026-12-03T12:20:00Z', kind: 'relearn', correct: true, mistakes: 0, rating: 3, recall: 0.99, stability: 0.8 },
    { reviewed_at: '2026-12-03T12:10:00Z', kind: 'practice', correct: true, mistakes: 0, rating: null, recall: null, stability: null },
    { reviewed_at: '2026-12-01T09:00:00Z', kind: 'due', correct: false, mistakes: 2, rating: 1, recall: 0.9, stability: 0.4 },
  ]);
  assert.deepEqual(rows[0], { when: '2026-12-03', result: '✓', kind: 'Relearn', counted: true, recall: '99%', stability: '0.8 days' });
  assert.deepEqual(rows[1], { when: '2026-12-03', result: '✓', kind: 'Practice', counted: false, recall: '', stability: 'unchanged' });
  assert.equal(rows[2].result, '✗ 2');
  assert.equal(kindLabel('partial'), 'Part of line');
});

test('schedule explanation', () => {
  const base = { scheduler: 'fsrs', retention: 0.9, max_interval: 60, fitted: true, days_since: 0, recall_now: 1 };
  assert.match(explainSchedule({ ...base, stability: null }), /Not reviewed yet/);
  const short = explainSchedule({ ...base, stability: 0.8, reviewed_on: '2026-12-03', next_review_on: '2026-12-04', recall_at_due: 0.88 });
  assert.match(short, /target of 90%\. Its memory lasts under a day, so that’s tomorrow/);
  assert.doesNotMatch(short, /default parameters/);
  const capped = explainSchedule({ ...base, stability: 200, reviewed_on: '2026-10-01', next_review_on: '2026-11-30', recall_at_due: 0.97, fitted: false });
  assert.match(capped, /capped at 60 days/);
  assert.match(capped, /default parameters/);
  const missed = explainSchedule({ ...base, stability: 0.3, reviewed_on: '2026-12-03', next_review_on: '2026-12-03' });
  assert.match(missed, /^The last review had a mistake, so it’s due again today\./);
  const later = explainSchedule({ ...base, stability: 9, reviewed_on: '2026-11-25', next_review_on: '2026-12-04', days_since: 8, recall_now: 0.91 });
  assert.match(later, /Today, 8 days since the last review, it’s 91%\./);
});

test('schedule explanation on fixed waits', () => {
  const base = { scheduler: 'ladder', stage: 3, stability: 4, days_since: 0, recall_now: 1, recall_at_due: 0.82 };
  assert.match(explainSchedule({ ...base, reviewed_on: '2026-12-05', next_review_on: '2026-12-12' }), /^Fixed waits: at stage 3 it’s due 7 days after a clean review\. FSRS predicts 82% recall by then\.$/);
  assert.match(explainSchedule({ ...base, reviewed_on: '2026-12-05', next_review_on: '2026-12-05' }), /^The last review had a mistake, so it’s due again today\.$/);
  assert.match(explainSchedule({ ...base, reviewed_on: '2026-12-01', next_review_on: '2026-12-12' }), /before fixed waits were switched on.*stage 3: 7 days/);
  assert.match(explainSchedule({ ...base, stability: null }), /Not reviewed yet/);
});
