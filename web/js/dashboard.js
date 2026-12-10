// Dashboard view: one opening's stats and lines with their review history, plus
// per-line and per-opening actions. Follows the repertoire panel's selected opening.

import { api } from './api.js';
import { GapsCard } from './gaps.js';
import { pct } from './memory-core.js';
import { showLineMemory } from './memory.js';
import { OffBookCards } from './offbook.js';
import { PausedCards } from './pausedcards.js';
import { resumeWithChecks } from './paused.js';
import { confirmDialog, describeDue, daysFromToday, fillOpeningSelect, fillTagSelect, formDialog, plural, store, toast } from './ui.js';
import {
  enableTips,
  masteryBar,
  renderActivity,
  renderBranches,
  renderForecast,
  renderOverview,
  renderStreaks,
  viewLines,
  weakestLines,
} from './insights.js';

const $ = (id) => document.getElementById(id);

/** SAN list -> "1.e4 c6 2.d4 d5" (lines always start from the initial position). */
export function formatLine(sans) {
  const out = [];
  sans.forEach((san, i) => out.push(i % 2 === 0 ? `${i / 2 + 1}.${san}` : san));
  return out.join(' ');
}

export class DashboardView {
  /**
   * @param {object} deps
   * @param {import('./repertoire.js').RepertoirePanel} deps.repertoire
   * @param {(opening, mode: 'due'|'all', lineId?: number|number[], tag?, label?: string) => void} deps.onTrain
   * @param {(sans: string[]) => void} deps.onShowLine
   */
  constructor({ repertoire, onTrain, onShowLine }) {
    Object.assign(this, { repertoire, onTrain, onShowLine });
    this.data = null;
    this.openStreaks = new Set(); // streak rows listing their lines
    this.openOpenings = new Set(); // overview openings showing their branches
    this.gaps = new GapsCard({ onShow: (sans) => this.onShowLine(sans) });
    this.offbook = new OffBookCards({ onShow: (sans) => this.onShowLine(sans), onChanged: () => this.repertoire.reloadOpenings() });
    this.paused = new PausedCards({
      onShow: (sans) => this.onShowLine(sans),
      onChanged: async () => {
        await this.repertoire.reloadOpenings().catch(() => {});
        await this.refresh();
      },
    });
    this.view = { sort: 'due', filter: 'all', search: '', ...store.get('dashView', {}) };
    this.el = {
      opening: $('dash-opening'),
      tag: $('dash-tag'),
      color: $('dash-color'),
      trainDue: $('dash-train-due'),
      trainAll: $('dash-train-all'),
      resetAll: $('dash-reset-all'),
      deleteAll: $('dash-delete-all'),
      deleteOpening: $('dash-delete-opening'),
      stats: {
        lines: $('stat-lines'),
        due: $('stat-due'),
        next: $('stat-next'),
        reviews: $('stat-reviews'),
        accuracy: $('stat-accuracy'),
      },
      lines: $('dash-lines'),
      empty: $('dash-empty'),
      menu: $('dash-menu'),
      trainWeak: $('dash-train-weak'),
      mastery: $('dash-mastery'),
      streaks: $('dash-streaks'),
      branches: $('dash-branches'),
      fcChart: $('fc-chart'),
      fcNote: $('fc-note'),
      ovList: $('ov-list'),
      ovRep: $('ov-rep'),
      actGrid: $('act-grid'),
      actSummary: $('act-summary'),
      sort: $('dash-sort'),
      filter: $('dash-filter'),
      search: $('dash-search'),
      showing: $('dash-showing'),
      trainShown: $('dash-train-shown'),
    };
    const e = this.el;
    e.opening.addEventListener('change', async () => {
      this.repertoire.selectOpening(Number(e.opening.value), true);
      await this.refresh();
    });
    e.tag.addEventListener('change', () => this.repertoire.setTagFilter(e.tag.value ? Number(e.tag.value) : null));
    const tag = () => this.repertoire.currentTag();
    e.trainDue.addEventListener('click', () => this._opening() && this.onTrain(this._opening(), 'due', null, tag()));
    e.trainAll.addEventListener('click', () => this._opening() && this.onTrain(this._opening(), 'all', null, tag()));
    e.trainWeak.addEventListener('click', () => {
      const weak = weakestLines(this.data?.lines ?? []);
      if (weak.length) this.onTrain(this._opening(), 'all', weak.map((l) => l.id), null, 'weakest lines');
    });
    e.trainShown.addEventListener('click', () => {
      const shown = viewLines(this.data?.lines ?? [], this.view);
      const label = this.view.filter === 'bookmarked' && !this.view.search.trim() ? 'bookmarked lines' : 'shown lines';
      if (shown.length) this.onTrain(this._opening(), 'all', shown.map((l) => l.id), null, label);
    });
    e.sort.value = this.view.sort;
    e.filter.value = this.view.filter;
    e.search.value = this.view.search;
    const changeView = () => {
      this.view = { sort: e.sort.value, filter: e.filter.value, search: e.search.value };
      store.set('dashView', this.view);
      if (this.data) this._renderLines();
    };
    e.sort.addEventListener('change', changeView);
    e.filter.addEventListener('change', changeView);
    e.search.addEventListener('input', changeView);
    this.tabs = [...document.querySelectorAll('#dashboard .dash-tab')];
    for (const t of this.tabs) t.addEventListener('click', () => this.showTab(t.dataset.pane));
    $('dashboard')
      .querySelector('.dash-tabs')
      .addEventListener('keydown', (ev) => {
        const i = this.tabs.findIndex((t) => t.dataset.pane === this.tab);
        const step = ev.key === 'ArrowRight' ? 1 : ev.key === 'ArrowLeft' ? -1 : 0;
        if (!step) return;
        ev.preventDefault();
        const next = this.tabs[(i + step + this.tabs.length) % this.tabs.length];
        this.showTab(next.dataset.pane);
        next.focus();
      });
    this.showTab(store.get('dashTab', 'overview'));
    enableTips(document.getElementById('dashboard'));
    e.resetAll.addEventListener('click', () => this._closeMenu() || this.resetAll());
    e.deleteAll.addEventListener('click', () => this._closeMenu() || this.deleteAll());
    e.deleteOpening.addEventListener('click', () => this._closeMenu() || this.deleteOpening());
  }

  _opening() {
    return this.repertoire._opening();
  }

  /** Switch sub-tab: overview | lines | progress | gaps | deviations (remembered per device). */
  showTab(name) {
    if (!this.tabs.some((t) => t.dataset.pane === name)) name = 'overview';
    this.tab = name;
    store.set('dashTab', name);
    for (const t of this.tabs) {
      const on = t.dataset.pane === name;
      t.setAttribute('aria-selected', String(on));
      t.tabIndex = on ? 0 : -1;
      $(`dash-pane-${t.dataset.pane}`).hidden = !on;
    }
    if (name === 'overview') this._scrollActivity();
    if (name === 'deviations') this.offbook?.load(); // a drill or training may have added some
  }

  _scrollActivity() {
    const scroller = this.el.actGrid.parentElement;
    scroller.scrollLeft = scroller.scrollWidth; // most recent weeks in view on narrow screens
  }

  _closeMenu() {
    this.el.menu.open = false;
  }

  async refresh() {
    this._refreshBand(); // overview + activity load alongside the opening
    const openings = this.repertoire.openings;
    const sel = this.el.opening;
    fillOpeningSelect(sel, openings);
    const opening = this._opening();
    const hasOpening = Boolean(opening);
    this.paused.setContext(this.repertoire.repId, opening ?? null);
    this.paused.load();
    for (const b of [sel, this.el.trainAll, this.el.resetAll, this.el.deleteAll, this.el.deleteOpening]) b.disabled = !hasOpening;
    if (!hasOpening) {
      this.data = null;
      this._renderEmpty(
        this.repertoire.repId
          ? 'No openings yet. Create one from the Board view with the + next to Opening.'
          : 'No repertoire yet. Create one from the Board view.',
      );
      return;
    }
    sel.value = String(opening.id);
    this.gaps.setOpening(opening);
    this.offbook.setOpening(opening);

    const tags = this.repertoire.tags;
    const tagSel = this.el.tag;
    fillTagSelect(tagSel, tags, { rest: true, label: (t) => t.name });
    const tagId = this.repertoire.tagId;
    tagSel.value = tagId ? String(tagId) : '';
    tagSel.hidden = tags.length === 0;

    let data;
    try {
      data = await api.dashboard(opening.id, tagId);
    } catch (err) {
      this._renderEmpty(`Couldn't load the dashboard: ${err.message}`);
      return;
    }
    if (this._opening()?.id !== data.opening.id || this.repertoire.tagId !== (data.rest ? -data.tag_id : data.tag_id)) return; // changed meanwhile
    // Paused lines are only listed (Show: Paused); everything else works on the live ones.
    data.allLines = data.lines;
    data.lines = data.lines.filter((l) => !l.paused);
    this.data = data;
    this._render();
  }

  async _refreshBand() {
    const repId = this.repertoire.repId;
    const rep = this.repertoire.repertoires?.find?.((r) => r.id === repId);
    this.el.ovRep.textContent = rep ? `· ${rep.name}` : '';
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    const [ov, act] = await Promise.all([
      repId ? api.overview(repId).catch(() => null) : null,
      api.activity(tz).catch(() => null),
    ]);
    if (repId !== this.repertoire.repId) return;
    this.overview = ov?.openings ?? [];
    this._renderOverview();
    if (act) {
      renderActivity(this.el.actGrid, this.el.actSummary, act);
      this._scrollActivity();
    }
  }

  _renderOverview() {
    renderOverview(
      this.el.ovList,
      this.overview ?? [],
      this._opening()?.id,
      async (id) => {
        this.repertoire.selectOpening(id, true);
        await this.refresh();
      },
      { open: this.openOpenings, onPickBranch: (openingId, tagId) => this._showBranch(openingId, tagId) },
    );
  }

  /** From the overview: open an opening's dashboard on one branch, at its progress. */
  async _showBranch(openingId, tagId) {
    if (openingId !== this._opening()?.id) {
      this.repertoire.selectOpening(openingId, true);
      await this.repertoire.loadTags();
    }
    this.showTab('progress');
    this.repertoire.setTagFilter(tagId); // refreshes the dashboard through onTagsChanged
  }

  _renderEmpty(text) {
    this.el.color.textContent = '';
    this.el.trainDue.textContent = 'Train due';
    this.el.trainDue.disabled = true;
    for (const v of Object.values(this.el.stats)) v.textContent = '—';
    this.el.trainWeak.disabled = true;
    this.el.mastery.innerHTML = '';
    this.el.streaks.innerHTML = '';
    this.el.branches.innerHTML = '';
    this.el.fcChart.innerHTML = '';
    this.el.fcNote.textContent = '';
    this.el.showing.textContent = '';
    this.el.trainShown.hidden = true;
    this.el.lines.innerHTML = '';
    this.el.empty.textContent = text;
    this.el.empty.hidden = false;
  }

  _render() {
    const { opening, stats, lines } = this.data;
    const e = this.el;
    e.color.textContent = `You play ${opening.color === 'white' ? 'White' : 'Black'}`;
    e.trainDue.textContent = `Train due (${stats.due})`;
    e.trainDue.disabled = stats.due === 0;
    e.trainAll.disabled = stats.lines === 0;
    e.stats.lines.textContent = stats.lines;
    e.stats.lines.title = stats.paused ? `${plural(stats.paused, 'paused line')} not counted (Lines › Show › Paused)` : '';
    e.stats.due.textContent = stats.due;
    e.stats.next.textContent = stats.next_review_on ? describeDue(stats.next_review_on) : '—';
    e.stats.reviews.textContent = stats.reviews;
    e.stats.accuracy.textContent = stats.accuracy === null ? '—' : `${Math.round(stats.accuracy * 100)}%`;

    const weak = weakestLines(lines);
    e.trainWeak.textContent = `Train weakest (${weak.length})`;
    e.trainWeak.disabled = weak.length === 0;
    e.mastery.innerHTML = '';
    e.mastery.appendChild(masteryBar(stats.mastery));
    const tagNames = new Map(this.repertoire.tags.map((t) => [t.id, t.name]));
    const rule = document.getElementById('sb-rule');
    if (rule) {
      rule.textContent =
        this.data?.stats?.scheduler === 'fsrs'
          ? 'stage from how long FSRS expects you to remember the line'
          : 'up one for each right review when due, down one for a mistake';
    }
    renderStreaks(e.streaks, lines, (rows, label) => this.onTrain(this._opening(), 'all', rows.map((l) => l.id), null, label), {
      open: this.openStreaks,
      tagNames,
      onShowLine: (sans) => this.onShowLine(sans),
    });
    const tagId = this.repertoire.tagId;
    renderBranches(e.branches, this.data.branches ?? [], {
      selectedId: tagId,
      onPick: (b) => this.repertoire.setTagFilter(b.id === tagId ? null : b.id), // tap again for all lines
    });
    renderForecast(e.fcChart, e.fcNote, this.data.forecast);
    this._renderOverview();
    this._renderLines();
  }

  _renderLines() {
    const e = this.el;
    const all = this.data.lines;
    const pausedView = this.view.filter === 'paused';
    const shown = viewLines(this.data.allLines ?? all, this.view);
    const nPaused = this.data.stats.paused ?? 0;
    e.lines.innerHTML = '';
    e.showing.textContent = pausedView
      ? `${plural(shown.length, 'paused line')}`
      : all.length
        ? `Showing ${shown.length} of ${plural(all.length, 'line')}${nPaused ? ` (${nPaused} paused)` : ''}`
        : '';
    e.empty.hidden = shown.length > 0;
    e.empty.textContent = pausedView
      ? 'No paused lines. Pause a branch on the Board view with Pause line.'
      : !all.length
      ? this.data.tag_id
        ? 'No lines pass through this branch’s position.'
        : 'No lines yet. Add some from the Board view with Add line.'
      : this.view.filter === 'bookmarked' && !this.view.search.trim()
        ? 'No bookmarked lines. Tap ☆ on a line, here or while training, to bookmark it.'
        : 'No lines match. Change Show or clear the move search.';
    // Train exactly what the list shows (only offered when it's narrower than Train all).
    const narrowed = !pausedView && shown.length > 0 && shown.length < all.length;
    e.trainShown.hidden = !narrowed;
    e.trainShown.textContent =
      this.view.filter === 'bookmarked' && !this.view.search.trim()
        ? `Train bookmarked (${shown.length})`
        : `Train shown (${shown.length})`;
    for (const line of shown) e.lines.appendChild(this._lineRow(line));
  }

  _lineRow(line) {
    const row = document.createElement('div');
    row.className = 'dash-line';
    row.dataset.lineId = line.id;

    const moves = document.createElement('div');
    moves.className = 'dash-moves';
    moves.textContent = formatLine(line.moves);
    const names = new Map(this.repertoire.tags.map((t) => [t.id, t.name]));
    const chips = (line.tags ?? []).filter((id) => names.has(id));
    if (chips.length) {
      const tagRow = document.createElement('div');
      for (const id of chips) {
        const chip = document.createElement('span');
        chip.className = 'line-tag';
        chip.textContent = names.get(id);
        tagRow.appendChild(chip);
      }
      moves.appendChild(tagRow);
    }
    if (line.bookmarked) moves.appendChild(this._noteButton(line));

    const due = document.createElement('div');
    due.className = 'dash-due';
    due.textContent = line.paused ? 'Paused' : describeDue(line.next_review_on);
    if (line.paused) row.classList.add('is-paused');
    else if (daysFromToday(line.next_review_on) <= 0) due.classList.add('is-due');

    // Stage, and recall now underneath; opens the line's memory (FSRS numbers and history).
    const streak = document.createElement('button');
    streak.type = 'button';
    streak.className = 'dash-streak link-button';
    const stage = document.createElement('span');
    stage.className = 'dash-stage';
    stage.textContent = `Stage ${line.streak}`;
    streak.appendChild(stage);
    if (line.recall != null) {
      const recall = document.createElement('span');
      recall.className = 'dash-recall';
      recall.textContent = `${pct(line.recall)} recall`;
      streak.appendChild(recall);
    }
    streak.title =
      `${line.correct} of ${plural(line.reviews, 'review')} without mistakes` +
      (line.stability != null ? `. Predicted recall today ${pct(line.recall)}.` : '') +
      ' Click for details.';
    streak.addEventListener('click', () => showLineMemory(line.id, formatLine(line.moves)));

    const recent = document.createElement('div');
    recent.className = 'dash-recent';
    recent.setAttribute('aria-label', `Last results: ${line.recent.map((r) => (r ? 'correct' : 'mistake')).join(', ') || 'none'}`);
    for (let i = 0; i < 5 - line.recent.length; i++) recent.appendChild(this._dot('empty'));
    for (const ok of line.recent) recent.appendChild(this._dot(ok ? 'good' : 'bad'));

    const actions = document.createElement('div');
    actions.className = 'dash-actions-row';
    const star = this._button(line.bookmarked ? '★' : '☆', () => this.toggleBookmark(line), 'star');
    star.setAttribute('aria-pressed', String(Boolean(line.bookmarked)));
    star.title = line.bookmarked ? 'Remove bookmark' : 'Bookmark this line';
    star.setAttribute('aria-label', star.title);
    actions.append(
      star,
      line.paused
        ? this._button('Resume', () => this.resumeLine(line), 'primary')
        : this._button('Train', () => this.onTrain(this._opening(), 'all', line.id, null), 'primary'),
      this._button('Show', () => this.onShowLine(line.moves)),
      this._button('Reset', () => this.resetLine(line)),
      ...(line.paused ? [] : [this._button('Pause', () => this.pauseLine(line))]),
      this._button('Delete', () => this.deleteLine(line), 'danger-outline'),
    );

    row.append(moves, due, streak, recent, actions);
    return row;
  }

  _noteButton(line) {
    const note = document.createElement('button');
    note.type = 'button';
    note.className = `line-note${line.bookmark_note ? '' : ' empty'}`;
    note.textContent = line.bookmark_note || 'Add a note';
    note.title = 'Edit the bookmark note';
    note.addEventListener('click', () => this.editNote(line));
    return note;
  }

  _dot(kind) {
    const d = document.createElement('span');
    d.className = `dot ${kind}`;
    d.textContent = kind === 'good' ? '✓' : kind === 'bad' ? '✗' : '';
    return d;
  }

  _button(label, onClick, cls = '') {
    const b = document.createElement('button');
    b.type = 'button';
    b.className = `small ${cls}`;
    b.textContent = label;
    b.addEventListener('click', onClick);
    return b;
  }

  // ---- actions ------------------------------------------------------------

  async _after(message) {
    toast(message);
    await this.repertoire.reloadOpenings().catch(() => {});
    await this.refresh();
  }

  // ---- bookmarks ------------------------------------------------------------

  /** Update one line in place (no full reload, so the list doesn't jump). */
  _setLineBookmark(line, bookmarked, note) {
    line.bookmarked = bookmarked;
    line.bookmark_note = note;
    this._renderLines();
  }

  async toggleBookmark(line) {
    try {
      if (!line.bookmarked) {
        await api.setBookmark(line.id);
        this._setLineBookmark(line, true, null);
        toast('Bookmarked');
        return;
      }
      if (line.bookmark_note) {
        const ok = await confirmDialog('Remove this bookmark?', `${formatLine(line.moves)}\n\nIts note is deleted too:\n“${line.bookmark_note}”`, 'Remove');
        if (!ok) return;
      }
      await api.removeBookmark(line.id);
      this._setLineBookmark(line, false, null);
      toast('Bookmark removed');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async editNote(line) {
    const res = await formDialog({
      title: 'Bookmark note',
      message: formatLine(line.moves),
      fields: [{ name: 'note', label: 'Note (leave empty for none)', value: line.bookmark_note ?? '', required: false, maxLength: 500 }],
    });
    if (res === null) return;
    try {
      const saved = await api.setBookmark(line.id, res.note);
      this._setLineBookmark(line, true, saved.note);
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async resetLine(line) {
    const ok = await confirmDialog(
      'Reset this line?',
      `${formatLine(line.moves)}\n\nIts review history is cleared and it becomes due today.`,
      'Reset',
    );
    if (!ok) return;
    try {
      await api.resetLine(line.id);
      await this._after('Line reset');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async pauseLine(line) {
    try {
      await api.pauseLines([line.id]);
      await this._after('Line paused: it’s under Show › Paused until you resume it');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async resumeLine(line) {
    try {
      const r = await resumeWithChecks((opts) => api.resumeLines([line.id], opts), 'this line');
      if (r?.resumed) {
        await this.repertoire.reloadOpenings().catch(() => {});
        await this.refresh();
      }
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async deleteLine(line) {
    const ok = await confirmDialog('Delete this line?', `${formatLine(line.moves)}\n\nIt can't be undone.`);
    if (!ok) return;
    try {
      await api.deleteLine(line.id);
      await this._after('Line deleted');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async resetAll() {
    const o = this._opening();
    if (!o) return;
    const ok = await confirmDialog(
      `Reset all lines in ${o.name}?`,
      `The review history of ${plural(o.lines + (o.paused ?? 0), 'line')}${o.paused ? ` (${o.paused} paused)` : ''} is cleared and they all become due today.`,
      'Reset all',
    );
    if (!ok) return;
    try {
      const res = await api.resetOpening(o.id);
      await this._after(`Reset ${plural(res.lines, 'line')}`);
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async deleteAll() {
    const o = this._opening();
    if (!o) return;
    const ok = await confirmDialog(
      `Delete all lines in ${o.name}?`,
      `${plural(o.lines + (o.paused ?? 0), 'line')}${o.paused ? ` (${o.paused} paused)` : ''} and their review history will be deleted. The opening itself is kept. It can't be undone.`,
      'Delete all',
    );
    if (!ok) return;
    try {
      const res = await api.deleteAllLines(o.id);
      await this._after(`Deleted ${plural(res.lines, 'line')}`);
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async deleteOpening() {
    await this.repertoire.deleteOpening(); // asks for confirmation itself
    await this.refresh();
  }
}
