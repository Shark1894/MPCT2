// Dashboard › Deviations: the deviations you've faced in the deviation drill, and the moves you
// keep playing instead of your repertoire's. Nothing is added to your repertoire unless you ask.

import { api } from './api.js';
import { VERDICT_TEXT } from './deviation-core.js';
import { button, el } from './dom.js';
import { formatMoves } from './insights.js';
import { GOOD_LOSS } from './move-judge.js';
import { confirmDialog, daysFromToday, plural, store, toast } from './ui.js';

const $ = (id) => document.getElementById(id);
const FILTERS = [
  ['all', 'All'],
  ['misses', 'Misses'],
  ['due', 'Due'],
];
const PAGE = 20;

/** When a deviation comes back: "due today", "in 3 days", or "" when it isn't scheduled. */
export function reviewText(item) {
  if (item.added_line_id) return 'in your repertoire now';
  if (!item.next_review_on) return '';
  const d = daysFromToday(item.next_review_on);
  return d <= 0 ? 'review due' : d === 1 ? 'review tomorrow' : `review in ${d} days`;
}

/** Which deviations a filter shows. */
export function filterItems(items, filter) {
  if (filter === 'misses') return items.filter((i) => i.verdict === 'autopilot' || i.verdict === 'wrong');
  if (filter === 'due') return items.filter((i) => i.due);
  return items;
}

export class OffBookCards {
  /**
   * @param {object} deps
   * @param {(sans: string[]) => void} deps.onShow  put these moves (from the start) on the board
   * @param {() => void} deps.onChanged  the repertoire changed (a line was added)
   */
  constructor({ onShow, onChanged }) {
    Object.assign(this, { onShow, onChanged });
    this.opening = null;
    this.items = [];
    this.alts = [];
    this.shown = PAGE;
    this.el = {
      filters: $('dev-filters'),
      status: $('dev-status'),
      list: $('dev-list'),
      more: $('dev-more'),
      altStatus: $('alt-status'),
      altList: $('alt-list'),
    };
    for (const [id, label] of FILTERS) {
      const b = button(label, 'tr-chip-btn', () => {
        store.set('devFilter', id);
        this.shown = PAGE;
        this._render();
      });
      b.dataset.filter = id;
      this.el.filters.appendChild(b);
    }
    this.el.more.addEventListener('click', () => {
      this.shown += PAGE;
      this._renderDeviations();
    });
  }

  async setOpening(opening) {
    if (this.opening?.id !== opening?.id) this.shown = PAGE;
    this.opening = opening;
    await this.load();
  }

  async load() {
    const o = this.opening;
    if (!o) return;
    let devs, alts;
    try {
      [devs, alts] = await Promise.all([api.deviations(o.id), api.alternatives(o.id)]);
    } catch (err) {
      this.el.status.textContent = `Couldn't load deviations: ${err.message}`;
      return;
    }
    if (this.opening?.id !== o.id) return;
    this.items = devs.items;
    this.due = devs.due;
    this.alts = alts;
    this._render();
  }

  _render() {
    this._renderDeviations();
    this._renderAlternatives();
  }

  // ---- deviations faced ----------------------------------------------------------------

  _renderDeviations() {
    const e = this.el;
    const filter = store.get('devFilter', 'all');
    for (const b of e.filters.children) b.setAttribute('aria-pressed', String(b.dataset.filter === filter));
    const items = filterItems(this.items, filter);
    const misses = filterItems(this.items, 'misses').length;
    e.status.textContent = this.items.length
      ? `${plural(this.items.length, 'deviation')} faced, ${misses} missed${this.due ? `, ${this.due} due for review` : ''}. Misses come back in the deviation drill.`
      : 'None yet. Start a Deviation drill from the Board view’s training buttons: the app plays your lines and sometimes leaves your repertoire.';
    e.list.replaceChildren(...items.slice(0, this.shown).map((i) => this._deviationRow(i)));
    e.more.hidden = items.length <= this.shown;
    e.more.textContent = `Show more (${items.length - this.shown} more)`;
  }

  _deviationRow(i) {
    const li = el('li', `pp-item dev-item v-${i.verdict}`);
    li.dataset.id = String(i.id);
    const path = el('div', 'pp-path');
    const before = i.sans.slice(0, -1);
    path.append(el('span', 'pp-before', before.length ? `${formatMoves(before)} ` : ''), el('strong', 'pp-move', formatMoves([i.sans.at(-1)], i.sans.length)));
    const pill = el('span', `dev-pill v-${i.verdict}`, VERDICT_TEXT[i.verdict]);
    path.append(' ', pill);
    const facts = el('div', 'pp-wrong');
    const good = i.reply_loss < GOOD_LOSS;
    facts.textContent =
      `Your line has ${i.book_san} here. You replied ${i.reply_san}` +
      (i.reply_uci === i.best_uci ? ' (the engine’s best).' : good ? `, within 5% of the best (${i.best_san}).` : `, giving away ${Math.round(i.reply_loss)}%. Better: ${i.best_san}.`) +
      (i.usual_san ? ` Your usual reply to ${i.book_san} is ${i.usual_san}.` : '');
    const meta = el('div', 'meta pp-meta');
    const bits = [i.times_faced > 1 ? `faced ${i.times_faced} times` : 'faced once'];
    if (i.reviews) bits.push(`${i.correct} of ${plural(i.reviews, 'review')} right`);
    const when = reviewText(i);
    if (when) bits.push(when);
    meta.textContent = bits.join(' · ');
    const actions = el('div', 'pp-actions');
    actions.append(button('Show', 'small', () => this.onShow(i.sans)));
    if (!i.added_line_id) {
      const add = button(`Add ${i.best_san} to repertoire`, 'small', () => this._add(i, i.best_uci, i.best_san));
      add.title = 'Save this deviation with the engine’s best reply as a line in this opening';
      actions.append(add);
      if (good && i.reply_uci !== i.best_uci) actions.append(button(`Add ${i.reply_san}`, 'small', () => this._add(i, i.reply_uci, i.reply_san)));
    }
    const remove = button('Remove', 'small', () => this._remove(i));
    remove.title = 'Take it off the list (and out of reviews). Facing it again brings it back.';
    actions.append(remove);
    li.append(path, facts, meta, actions);
    return li;
  }

  async _add(i, uci, san) {
    const ok = await confirmDialog('Add to your repertoire?', `${formatMoves([...i.sans, san])}\nwill be saved as a line in ${this.opening.name}.`, 'Add line');
    if (!ok) return;
    try {
      const r = await api.addDeviation(i.id, uci);
      toast(r.status === 'exists' ? 'That line is already in your repertoire.' : 'Added to your repertoire. It’ll be due for training today.');
      this.onChanged?.();
    } catch (err) {
      toast(err.message, 'error');
    }
    await this.load();
  }

  async _remove(i) {
    try {
      await api.removeDeviation(i.id);
    } catch (err) {
      toast(err.message, 'error');
    }
    await this.load();
  }

  // ---- moves you keep playing instead ---------------------------------------------------

  _renderAlternatives() {
    const e = this.el;
    e.altStatus.textContent = this.alts.length
      ? 'You’ve played these instead of your repertoire move at least 3 times, each time within 5% of the engine’s best. Maybe they suit you better?'
      : 'Nothing yet. When you keep playing the same good move instead of your repertoire’s (3 times, each within 5% of the best), it shows up here.';
    e.altList.replaceChildren(...this.alts.map((a) => this._altRow(a)));
  }

  _altRow(a) {
    const li = el('li', 'pp-item alt-item');
    const path = el('div', 'pp-path');
    const ply = a.path.length + 1;
    path.append(el('span', 'pp-before', a.path.length ? `${formatMoves(a.path.map((m) => m.san))} ` : ''), el('strong', 'pp-move', formatMoves([a.san], ply)));
    const facts = el('div', 'pp-wrong', `Instead of ${a.book.map((m) => m.san).join(' or ')}: ${a.count} times, never more than ${a.worst_loss}% worse than the best.`);
    const actions = el('div', 'pp-actions');
    actions.append(button('Show', 'small', () => this.onShow([...a.path.map((m) => m.san), a.san])));
    const make = button('Make this my move', 'small primary', () => this._makeMine(a));
    make.title = 'Add it to your repertoire as a line from here, then carry on building it on the board';
    actions.append(make, button('Keep mine', 'small', () => this._keep(a)));
    li.append(path, facts, actions);
    return li;
  }

  async _makeMine(a) {
    const book = a.book.map((m) => m.san).join(' or ');
    const ok = await confirmDialog(
      'Make this your move?',
      `${formatMoves([...a.path.map((m) => m.san), a.san])} is added to ${this.opening.name} as a new line. ` +
        `Your ${book} branch is paused (kept, so you can resume it later), and the new line needs your moves after ${a.san}.`,
      'Add line',
    );
    if (!ok) return;
    try {
      await api.addLine(this.opening.id, [...a.path.map((m) => m.uci), a.uci]);
      const { paused } = await api.keepMove(this.opening.repertoire_id, this.opening.color, a.position_id, a.uci);
      toast(`Added${paused ? ` and paused ${plural(paused, 'line')} with ${book}` : ''}. The board shows it: carry on adding your moves after ${a.san}.`);
      this.onChanged?.();
      this.onShow([...a.path.map((m) => m.san), a.san]);
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async _keep(a) {
    try {
      await api.dismissAlternative(this.opening.id, a.position_id, a.uci);
    } catch (err) {
      toast(err.message, 'error');
    }
    await this.load();
  }
}
