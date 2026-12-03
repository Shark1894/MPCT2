// Pure helpers for showing a line's FSRS memory (app/core/srs.py): stability, recall and
// why the next review is when it is. No DOM, so they're unit tested.

/** "0.8 days", "2.3 days", "14 days", "1 day". */
export function fmtDays(d) {
  if (d == null) return '—';
  if (d >= 10) return `${Math.round(d)} days`;
  const v = Math.round(d * 10) / 10;
  return v === 1 ? '1 day' : `${v} days`;
}

/** 0.843 → "84%". */
export function pct(r) {
  return r == null ? '—' : `${Math.round(r * 100)}%`;
}

function ago(days) {
  if (days === 0) return 'the same day as the last review';
  if (days === 1) return '1 day after the last review';
  return `${days} days after the last review`;
}

/**
 * One line for the end-of-line card from a saved review (POST /api/lines/{id}/reviews), or ''
 * for a line that has no memory yet.
 */
export function memorySummary(r) {
  if (!r || r.stability == null) return '';
  if (!r.counted) return `Memory unchanged: lasts ${fmtDays(r.stability)}.`;
  if (r.stability_before == null) return `Memory now lasts ${fmtDays(r.stability)} (first review).${r.correct ? '' : reason(r)}`;
  const change = `Memory now lasts ${fmtDays(r.stability)} (was ${fmtDays(r.stability_before)}).`;
  const before = r.recall != null && r.days_since != null ? ` Predicted recall going in: ${pct(r.recall)}, ${ago(r.days_since)}.` : '';
  return change + before + reason(r);
}

/** Why the memory moved as little (or as much) as it did. */
function reason(r) {
  if (!r.correct) return ' A mistake cuts the memory back, so you’ll see it again today.';
  if (r.days_since === 0) return ' A same-day review only adds a little: it doesn’t yet show you’ll remember it tomorrow.';
  if (r.recall != null && r.recall >= 0.97) return ' You weren’t close to forgetting it, so it grows less than a review nearer the due date would.';
  return '';
}

const KINDS = {
  due: 'Due',
  early: 'Early',
  relearn: 'Relearn',
  practice: 'Practice',
  partial: 'Part of line',
  transposed: 'Transposed',
};

export function kindLabel(kind) {
  return KINDS[kind] ?? kind;
}

/** Rows for the history table (newest first, as the API gives them). */
export function historyRows(reviews) {
  return reviews.map((r) => ({
    when: String(r.reviewed_at).slice(0, 10),
    result: r.correct ? '✓' : `✗ ${r.mistakes}`,
    kind: kindLabel(r.kind),
    counted: r.rating != null,
    recall: r.rating != null ? pct(r.recall) : '',
    stability: r.rating != null ? fmtDays(r.stability) : 'unchanged',
  }));
}

/** Sentences explaining a line's schedule, from GET /api/lines/{id}/memory. */
export function explainSchedule(m) {
  if (m.stability == null) return 'Not reviewed yet: it’s due as soon as it’s new.';
  const target = pct(m.retention);
  const gap = m.reviewed_on ? Math.round((Date.parse(m.next_review_on) - Date.parse(m.reviewed_on)) / 86400000) : null;
  let s = `It’s due when predicted recall falls to your target of ${target}`;
  if (gap === m.max_interval && m.recall_at_due != null && m.recall_at_due > m.retention + 0.02) {
    s += `, but waits are capped at ${fmtDays(m.max_interval)}, so it’s due before then`;
  } else if (gap === 0) {
    s = 'The last review had a mistake, so it’s due again today';
  } else if (gap === 1 && m.stability < 1) {
    s += `. Its memory lasts under a day, so that’s tomorrow (the shortest wait)`;
  }
  s += '.';
  if (m.days_since && m.recall_now != null) s += ` Today, ${m.days_since} ${m.days_since === 1 ? 'day' : 'days'} since the last review, it’s ${pct(m.recall_now)}.`;
  if (!m.fitted) s += ' FSRS is using its default parameters (Stats › Opening recall › Fit to my history tunes them to you).';
  return s;
}

/** Difficulty (1-10) in words. */
export function difficultyLabel(d) {
  if (d == null) return '—';
  const word = d < 4 ? 'easy' : d < 7 ? 'medium' : 'hard';
  return `${d.toFixed(1)} / 10 (${word})`;
}
