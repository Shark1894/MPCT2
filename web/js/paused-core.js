// Paused lines and repertoire conflicts: wording, free of the page (unit tested).

import { formatMoves } from './insights.js';

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** "after 1.e4 e5 2.Nf3 Nc6" (or "at the start") for a conflict's position. */
export function conflictWhere(c) {
  return c.path.length ? `after ${formatMoves(c.path)}` : 'at the start';
}

/** One move of a conflict: "Bb5 (Open Games, 2 lines)". */
export function conflictMove(m) {
  const where = m.openings.map((o) => o.name).join(', ');
  return `${m.san} (${where ? `${where}, ` : ''}${plural(m.lines, 'line')})`;
}

/** A conflict in a sentence: "After 1.e4 e5 2.Nf3 Nc6: Bb5 (Open Games, 2 lines) or Bc4 (Italian, 1 line)." */
export function describeConflict(c) {
  const where = conflictWhere(c);
  return `${where[0].toUpperCase()}${where.slice(1)}: ${c.moves.map(conflictMove).join(' or ')}.`;
}

/** Text for a list of conflicts (at most `max`, then "and N more"). */
export function describeConflicts(conflicts, max = 3) {
  const shown = conflicts.slice(0, max).map(describeConflict);
  if (conflicts.length > max) shown.push(`…and ${conflicts.length - max} more.`);
  return shown.join('\n');
}

/** The SAN of a paused branch: "1.e4 e5 2.Nf3" or "Whole opening" when the lines share nothing. */
export function branchName(b) {
  return b.path.length ? formatMoves(b.path) : 'Whole opening';
}

/** The text of the board's pause button for what's through the position. */
export function pauseButtonLabel(counts) {
  if (!counts || counts.lines === 0) return { label: 'Pause line', action: null };
  if (counts.live === 0) return { label: 'Resume line', action: 'resume' };
  return { label: 'Pause line', action: 'pause' };
}

/** "today", "yesterday", "12 days ago" for days since (≥ 0). */
export function daysAgo(days) {
  if (days <= 0) return 'today';
  if (days === 1) return 'yesterday';
  return `${days} days ago`;
}
