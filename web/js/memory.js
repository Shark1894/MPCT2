// A line's FSRS memory in a dialog: stability, difficulty, recall now, why it's due when it
// is, and its review history. Opened from the end-of-line card and the Dashboard's stage cell.

import { api } from './api.js';
import { describeDue, infoDialog, toast } from './ui.js';
import { LADDER_WAITS, difficultyLabel, explainSchedule, fmtDays, historyRows, pct } from './memory-core.js';

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}

function facts(m) {
  const dl = el('dl', 'memory-facts');
  const add = (term, value, help) => {
    const dt = el('dt', null, term);
    if (help) dt.title = help;
    dl.append(dt, el('dd', null, value));
  };
  add(
    'Stage',
    m.scheduler === 'fsrs' ? String(m.stage) : `${m.stage} (waits ${fmtDays(LADDER_WAITS[m.stage])})`,
    m.scheduler === 'fsrs'
      ? 'A label from stability: 0 under a day, 1 a day or more, 2 three days or more…'
      : 'Fixed waits: up a stage after a clean review when due, down one after a mistake',
  );
  add('Recall now', pct(m.recall_now), 'Predicted chance of playing the line perfectly today');
  add('Stability', fmtDays(m.stability), 'Days from the last review until predicted recall falls to 90%');
  add('Difficulty', difficultyLabel(m.difficulty), 'How hard FSRS thinks the line is to make stick: higher means stability grows more slowly');
  add('Last counted review', m.reviewed_on ?? '—');
  add('Next review', m.next_review_on ? `${describeDue(m.next_review_on)} (${m.next_review_on})` : '—');
  return dl;
}

function history(m) {
  const rows = historyRows(m.reviews);
  if (!rows.length) return [el('p', 'meta', 'No reviews yet.')];
  const wrap = el('div', 'memory-history');
  const table = el('table', 'memory-table');
  const head = el('tr');
  for (const h of ['Date', 'Result', 'Kind', 'Recall going in', 'Stability after']) head.appendChild(el('th', null, h));
  table.appendChild(el('thead')).appendChild(head);
  const body = table.appendChild(el('tbody'));
  for (const r of rows) {
    const tr = el('tr', r.counted ? null : 'not-counted');
    if (!r.counted) tr.title = 'Didn’t change the schedule';
    for (const v of [r.when, r.result, r.kind, r.recall, r.stability]) tr.appendChild(el('td', null, v));
    body.appendChild(tr);
  }
  wrap.appendChild(table);
  return [el('h3', null, 'Reviews'), wrap];
}

/** Open the memory dialog for a line. `label` (e.g. the moves) is shown under the title. */
export async function showLineMemory(lineId, label = '') {
  let m;
  try {
    m = await api.lineMemory(lineId);
  } catch (err) {
    toast(`Couldn’t load the line’s memory: ${err.message}`, 'error');
    return;
  }
  const nodes = [];
  if (label) nodes.push(el('p', 'meta memory-line', label));
  nodes.push(facts(m), el('p', 'memory-why', explainSchedule(m)), ...history(m));
  await infoDialog('Line memory', nodes);
}
