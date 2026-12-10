// Dashboard cards: Repertoire checks (positions where your live lines give two moves) and the
// opening's paused branches.

import { api } from './api.js';
import { button, el } from './dom.js';
import { formatMoves } from './insights.js';
import { branchName, conflictMove, daysAgo } from './paused-core.js';
import { resumeWithChecks } from './paused.js';
import { daysFromToday, plural, toast } from './ui.js';

export class PausedCards {
  /** onShow(sans): show moves on the board. onChanged(): lines were paused or resumed. */
  constructor({ onShow, onChanged }) {
    this.onShow = onShow;
    this.onChanged = onChanged;
    this.repId = null;
    this.opening = null;
    const $ = (id) => document.getElementById(id);
    this.el = {
      checksStatus: $('checks-status'),
      checksList: $('checks-list'),
      pausedCard: $('paused-card'),
      pausedOpening: $('paused-opening'),
      pausedList: $('paused-list'),
    };
  }

  setContext(repId, opening) {
    this.repId = repId;
    this.opening = opening;
  }

  async load() {
    const repId = this.repId;
    const opening = this.opening;
    const [conflicts, branches] = await Promise.all([
      repId ? api.conflicts(repId).catch((err) => err) : [],
      opening ? api.pausedBranches(opening.id).catch(() => []) : [],
    ]);
    if (repId !== this.repId || opening?.id !== this.opening?.id) return; // changed meanwhile
    this._renderChecks(conflicts);
    this._renderPaused(branches);
  }

  _renderChecks(conflicts) {
    const e = this.el;
    if (conflicts instanceof Error) {
      e.checksStatus.textContent = `Couldn’t check: ${conflicts.message}`;
      e.checksList.replaceChildren();
      return;
    }
    e.checksStatus.textContent = conflicts.length
      ? `${plural(conflicts.length, 'position')} where your live lines give more than one move. Keep one: the lines with the others are paused (not deleted).`
      : 'All clear: wherever it’s your move, your live lines agree on one move (across all openings of each colour).';
    e.checksList.replaceChildren(...conflicts.map((c) => this._conflictRow(c)));
  }

  _conflictRow(c) {
    const li = el('li', 'pp-item check-item');
    const path = el('div', 'pp-path');
    const colour = c.color === 'white' ? 'White' : 'Black';
    path.append(el('span', 'pp-before', c.path.length ? `${formatMoves(c.path)} ` : 'Start '), el('span', 'meta', `· ${colour}`));
    const facts = el('div', 'pp-wrong', c.moves.map(conflictMove).join(' or '));
    const actions = el('div', 'pp-actions');
    actions.append(button('Show', 'small', () => this.onShow(c.path)));
    for (const m of c.moves) {
      const keep = button(`Keep ${m.san}`, 'small', () => this._keep(c, m));
      keep.title = `Pause the lines that play ${c.moves.filter((x) => x !== m).map((x) => x.san).join(' or ')} here`;
      actions.append(keep);
    }
    li.append(path, facts, actions);
    return li;
  }

  async _keep(c, m) {
    try {
      const { paused } = await api.keepMove(this.repId, c.color, c.position_id, m.uci);
      toast(`Kept ${m.san}; paused ${plural(paused, 'line')}`);
      this.onChanged?.();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  _renderPaused(branches) {
    const e = this.el;
    e.pausedCard.hidden = !this.opening || branches.length === 0;
    e.pausedOpening.textContent = this.opening ? this.opening.name : '';
    e.pausedList.replaceChildren(...branches.map((b) => this._pausedRow(b)));
  }

  _pausedRow(b) {
    const li = el('li', 'pp-item paused-item');
    const path = el('div', 'pp-path');
    path.append(el('strong', 'pp-move', branchName(b)));
    const when = daysAgo(-daysFromToday(b.paused_at.slice(0, 10)));
    const facts = el('div', 'pp-wrong', `${plural(b.lines, 'line')} · paused ${when}`);
    const actions = el('div', 'pp-actions');
    actions.append(
      button('Show', 'small', () => this.onShow(b.path)),
      button('Resume', 'small primary', () => this._resume(b)),
    );
    li.append(path, facts, actions);
    return li;
  }

  async _resume(b) {
    try {
      const r = await resumeWithChecks((opts) => api.resumeLines(b.line_ids, opts), `the ${branchName(b)} branch`);
      if (r?.resumed) this.onChanged?.();
    } catch (err) {
      toast(err.message, 'error');
    }
  }
}
