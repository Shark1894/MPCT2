// Stats tab: where your time goes. A period's total and its split by category (openings,
// tactics, endgames, strategy, games, analysis), the last 30 days as stacked bars, and a
// breakdown by activity with its main openings, courses or drills. Then recall by stage: how
// often opening lines come back right after each stage's wait, against a target band.

import { api } from './api.js';
import { drillById } from './endgame-core.js';
import { button, el } from './dom.js';
import {
  CATEGORIES, ACTIVITIES, PERIODS, PER_MOVE, RECALL_PERIODS, axisTop, lineTarget, daily, duration, pct, recallVerdict, share, summarize, waitText,
} from './stats-core.js';
import { fillTagSelect, store, toast } from './ui.js';

const $ = (id) => document.getElementById(id);
const CAT = Object.fromEntries(CATEGORIES.map((c) => [c.id, c]));
const DAYS = 30;

function swatch(category) {
  const s = el('span', 'st-swatch');
  s.style.background = CAT[category]?.color ?? 'var(--text-dim)';
  s.setAttribute('aria-hidden', 'true');
  return s;
}

const detailName = (activity, detail) => (activity === 'endgame-drill' ? drillById(detail)?.name ?? detail : detail);

function shortDate(iso, opts = { day: 'numeric', month: 'short' }) {
  return new Date(`${iso}T12:00:00Z`).toLocaleDateString(undefined, { ...opts, timeZone: 'UTC' });
}

export class StatsView {
  /** @param {{flush: () => Promise<void>}} deps  sends the time being counted, so it shows */
  constructor(deps) {
    this.flush = deps.flush;
    this.el = $('stats-view');
    this.data = null;
  }

  async refresh() {
    await this.flush?.();
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
    const [time, recall] = await Promise.allSettled([api.timeSpent(tz), this._fetchRecall(), this._loadOpenings()]);
    if (time.status === 'rejected') toast(time.reason.message, 'error');
    this.data = time.status === 'fulfilled' ? time.value : null;
    this.recall = recall.status === 'fulfilled' ? recall.value : null;
    this.draw();
  }

  _fetchRecall() {
    const days = RECALL_PERIODS.find((p) => p.id === store.get('recallPeriod', 'all'))?.days ?? null;
    const scope = store.get('recallScope', {});
    return api.recall(days, { openingId: scope.opening ?? null, tagId: scope.tag ?? null });
  }

  /** Every opening (all repertoires) for the recall card's picker, and the chosen one's branches. */
  async _loadOpenings() {
    try {
      const reps = await api.repertoires();
      const lists = await Promise.all(reps.map((r) => api.openings(r.id).then((os) => os.map((o) => ({ ...o, repName: r.name })))));
      this.openings = lists.flat();
      this.multiRep = reps.length > 1;
      const scope = store.get('recallScope', {});
      if (scope.opening && !this.openings.some((o) => o.id === scope.opening)) store.set('recallScope', {});
      this.tags = scope.opening ? await api.tags(scope.opening) : [];
    } catch {
      this.openings = [];
      this.tags = [];
    }
  }

  async _setScope(scope) {
    store.set('recallScope', scope);
    try {
      if (scope.opening && !scope.tag) this.tags = await api.tags(scope.opening);
      if (!scope.opening) this.tags = [];
      this.recall = await this._fetchRecall();
    } catch (err) {
      toast(err.message, 'error');
    }
    this.el.querySelector('#st-recall')?.replaceWith(this._recallCard());
  }

  /** Opening and branch pickers for the recall card. */
  _scopePickers() {
    const scope = store.get('recallScope', {});
    const box = el('div', 'st-rc-scope');
    const os = el('select', 'st-rc-opening');
    os.id = 'st-recall-opening';
    os.setAttribute('aria-label', 'Opening');
    os.appendChild(new Option('All openings', ''));
    for (const [color, label] of [['white', 'White'], ['black', 'Black']]) {
      const group = (this.openings ?? []).filter((o) => o.color === color).sort((a, b) => a.name.localeCompare(b.name));
      if (!group.length) continue;
      const g = document.createElement('optgroup');
      g.label = label;
      for (const o of group) g.appendChild(new Option(this.multiRep ? `${o.name} (${o.repName})` : o.name, String(o.id)));
      os.appendChild(g);
    }
    os.value = scope.opening ? String(scope.opening) : '';
    os.addEventListener('change', () => this._setScope(os.value ? { opening: Number(os.value) } : {}));
    box.appendChild(os);
    if (scope.opening && this.tags?.length) {
      const ts = el('select', 'st-rc-branch');
      ts.id = 'st-recall-branch';
      ts.setAttribute('aria-label', 'Branch');
      fillTagSelect(ts, this.tags, { rest: true, label: (t) => t.name, all: 'Whole opening' });
      ts.value = scope.tag ? String(scope.tag) : '';
      ts.addEventListener('change', () => this._setScope({ opening: scope.opening, ...(ts.value ? { tag: Number(ts.value) } : {}) }));
      box.appendChild(ts);
    }
    return box;
  }

  hide() {}

  draw() {
    const box = this.el;
    box.replaceChildren();
    const period = store.get('statsPeriod', 'week');
    const head = el('div', 'st-head');
    const title = el('div', 'st-title');
    title.append(el('h2', 'dash-h st-h', 'Time spent'), el('p', 'meta st-sub', 'Counted while the app is open and you’ve touched it in the last 2 minutes.'));
    const chips = el('div', 'tr-chips');
    chips.setAttribute('role', 'group');
    chips.setAttribute('aria-label', 'Period');
    for (const p of PERIODS) {
      const b = button(p.label, 'tr-chip-btn', () => {
        store.set('statsPeriod', p.id);
        this.draw();
      });
      b.dataset.period = p.id;
      b.setAttribute('aria-pressed', String(p.id === period));
      chips.appendChild(b);
    }
    head.append(title, chips);
    box.appendChild(head);

    const d = this.data;
    if (!d) {
      box.appendChild(el('p', 'meta', 'Stats are unavailable right now.'));
      return;
    }
    const sum = summarize(d.rows, d.today, period);
    box.appendChild(this._split(sum, period));
    box.appendChild(this._daily(d));
    box.appendChild(this._breakdown(sum));
    const note = el('p', 'meta st-note');
    note.textContent = d.tracking_since
      ? `Tracking since ${new Date(d.tracking_since).toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })}. Before that, only rated puzzles, Woodpecker puzzles and endgame drills kept their times (each capped at 10 minutes).`
      : 'Tracking starts now. Until then, only rated puzzles, Woodpecker puzzles and endgame drills have times (each capped at 10 minutes).';
    box.appendChild(note);
    box.appendChild(this._recallCard());
  }

  /** Opening lines: share of due reviews right at each stage, against the target band. */
  _recallCard() {
    const card = el('section', 'dash-card st-recall');
    card.id = 'st-recall';
    card.setAttribute('aria-labelledby', 'st-recall-h');
    const head = el('div', 'st-head');
    const title = el('div', 'st-title');
    const h = el('h3', 'dash-h st-h', 'Opening recall by stage');
    h.id = 'st-recall-h';
    title.append(
      h,
      el(
        'p',
        'meta st-sub',
        'Due reviews of your repertoire lines, by the stage the line was at. One wrong move fails a line, so the target (shaded) depends on how long your lines are: ' +
          `about what you’d get remembering each of your moves ${pct(PER_MOVE.low)}–${pct(PER_MOVE.high)} of the time. Above it the waits could be longer; below it they’re too long.`,
      ),
    );
    const period = store.get('recallPeriod', 'all');
    const chips = el('div', 'tr-chips');
    chips.setAttribute('role', 'group');
    chips.setAttribute('aria-label', 'Recall period');
    for (const p of RECALL_PERIODS) {
      const b = button(p.label, 'tr-chip-btn', async () => {
        store.set('recallPeriod', p.id);
        try {
          this.recall = await this._fetchRecall();
        } catch (err) {
          toast(err.message, 'error');
        }
        this.el.querySelector('#st-recall')?.replaceWith(this._recallCard());
      });
      b.dataset.recall = p.id;
      b.setAttribute('aria-pressed', String(p.id === period));
      chips.appendChild(b);
    }
    const controls = el('div', 'st-rc-controls');
    controls.append(this._scopePickers(), chips);
    head.append(title, controls);
    card.appendChild(head);

    const r = this.recall;
    if (!r) {
      card.appendChild(el('p', 'meta', 'Recall stats are unavailable right now.'));
      return card;
    }
    if (!r.stages.some((x) => x.reviews)) {
      card.appendChild(el('p', 'meta', store.get('recallScope', {}).opening ? 'No due reviews here in this period yet.' : 'No due reviews in this period yet.'));
      return card;
    }
    const list = el('ul', 'st-rc');
    for (const x of r.stages) {
      const v = recallVerdict(x);
      const li = el('li', `st-rc-row v-${v.verdict}`);
      li.dataset.stage = String(x.stage);
      const name = el('div', 'st-rc-name');
      name.append(el('span', '', `Stage ${x.stage}`), el('span', 'meta', waitText(x.wait_days)));
      const meter = el('div', 'st-rc-meter');
      const target = x.reviews && x.stage > 0 ? lineTarget(x.your_moves) : null; // shown even when there are too few to judge
      if (target) {
        const band = el('span', 'st-rc-band');
        band.style.left = `${target.low * 100}%`;
        band.style.width = `${(target.high - target.low) * 100}%`;
        meter.appendChild(band);
      }
      if (v.rate != null) {
        const fill = el('span', 'st-rc-fill');
        fill.style.width = `${v.rate * 100}%`;
        meter.appendChild(fill);
      }
      const rate = el('div', 'st-rc-rate');
      rate.append(el('span', 'st-rc-pct', pct(v.rate)), el('span', 'meta', x.reviews ? `${x.correct}/${x.reviews}` : ''));
      const gap = x.median_gap_days == null ? '' : `typically ${x.median_gap_days} ${x.median_gap_days === 1 ? 'day' : 'days'} since the last review`;
      const n = Math.max(1, Math.round(x.your_moves ?? 1));
      const aim = target ? `aim ${pct(target.low)}–${pct(target.high)} for lines of ~${n} of your ${n === 1 ? 'move' : 'moves'}` : '';
      const verdict = el('div', 'st-rc-verdict');
      verdict.append(el('span', '', v.text), el('span', 'meta', [aim, gap].filter(Boolean).join(' · ')));
      li.append(name, meter, rate, verdict);
      li.title = `Stage ${x.stage} (${waitText(x.wait_days)}): ${x.reviews ? `${x.correct} of ${x.reviews} right (${pct(v.rate)})` : 'no reviews'}${aim ? `, ${aim}` : ''}${gap ? `, ${gap}` : ''}. ${v.text}.`;
      li.tabIndex = 0;
      li.setAttribute('aria-label', li.title);
      list.appendChild(li);
    }
    card.appendChild(list);

    const extra = [];
    if (r.relearn.reviews) extra.push(`Relearning straight after a mistake: ${pct(r.relearn.correct / r.relearn.reviews)} right (${r.relearn.correct}/${r.relearn.reviews}).`);
    if (r.early.reviews) extra.push(`${r.early.reviews} early ${r.early.reviews === 1 ? 'review' : 'reviews'} (before the line was due) not counted above.`);
    extra.push('A mistake drops a line two stages; puzzles from your games use the same schedule but aren’t counted here.');
    card.appendChild(el('p', 'meta st-note', extra.join(' ')));

    const det = el('details', 'st-table');
    det.appendChild(el('summary', '', 'Show as a table'));
    const table = el('table', 'st-tbl');
    const thead = el('tr');
    thead.append(el('th', '', 'Stage'), el('th', '', 'Wait'), el('th', 'num', 'Reviews'), el('th', 'num', 'Right'), el('th', 'num', 'Target'), el('th', 'num', 'Typical gap'), el('th', '', 'Verdict'));
    table.appendChild(thead);
    for (const x of r.stages) {
      const v = recallVerdict(x);
      const tr = el('tr');
      tr.append(
        el('td', '', String(x.stage)),
        el('td', '', waitText(x.wait_days)),
        el('td', 'num', String(x.reviews)),
        el('td', 'num', pct(v.rate)),
        el('td', 'num', v.target ? `${pct(v.target.low)}–${pct(v.target.high)}` : ''),
        el('td', 'num', x.median_gap_days == null ? '' : `${x.median_gap_days} d`),
        el('td', '', v.text),
      );
      table.appendChild(tr);
    }
    det.appendChild(table);
    card.appendChild(det);
    return card;
  }

  /** The period's total and its split by category: one bar plus a legend with times and shares. */
  _split(sum, period) {
    const card = el('section', 'dash-card st-split');
    card.setAttribute('aria-labelledby', 'st-split-h');
    const label = PERIODS.find((p) => p.id === period)?.label ?? '';
    const h = el('h3', 'dash-h', 'By category');
    h.id = 'st-split-h';
    h.appendChild(el('span', 'meta', period === 'all' ? 'all time' : period === 'today' ? 'today' : `last ${label}`));
    card.appendChild(h);
    const total = el('div', 'st-total');
    total.append(el('span', 'st-total-n', duration(sum.total)), el('span', 'meta', sum.total ? 'in total' : 'nothing yet in this period'));
    card.appendChild(total);

    const bar = el('div', 'st-bar');
    bar.setAttribute('role', 'img');
    bar.setAttribute(
      'aria-label',
      CATEGORIES.filter((c) => sum.byCategory[c.id])
        .map((c) => `${c.label} ${duration(sum.byCategory[c.id])} (${share(sum.byCategory[c.id], sum.total)})`)
        .join(', ') || 'No time recorded',
    );
    for (const c of CATEGORIES) {
      const v = sum.byCategory[c.id];
      if (!v) continue;
      const seg = el('span', 'st-bar-seg');
      seg.style.flexGrow = String(v);
      seg.style.background = c.color;
      seg.title = `${c.label}: ${duration(v)} (${share(v, sum.total)})`;
      bar.appendChild(seg);
    }
    if (!sum.total) bar.classList.add('empty');
    card.appendChild(bar);

    const legend = el('ul', 'st-legend');
    for (const c of CATEGORIES) {
      const v = sum.byCategory[c.id];
      const li = el('li', v ? '' : 'none');
      li.dataset.category = c.id;
      li.append(swatch(c.id), el('span', 'st-legend-name', c.label), el('span', 'st-legend-time', duration(v)), el('span', 'meta st-legend-share', share(v, sum.total)));
      legend.appendChild(li);
    }
    card.appendChild(legend);
    return card;
  }

  /** The last 30 days as stacked bars (categories in legend order), with a tooltip and a table. */
  _daily(d) {
    const days = daily(d.rows, d.today, DAYS);
    const card = el('section', 'dash-card st-daily');
    card.setAttribute('aria-labelledby', 'st-daily-h');
    const h = el('h3', 'dash-h', 'Last 30 days');
    h.id = 'st-daily-h';
    card.appendChild(h);
    const max = Math.max(...days.map((x) => x.total));
    if (!max) {
      card.appendChild(el('p', 'meta', 'Nothing in the last 30 days yet.'));
      return card;
    }
    const { top, step } = axisTop(max);
    const chart = el('div', 'st-chart');
    const plot = el('div', 'st-plot');
    for (let v = 0; v <= top; v += step) {
      const g = el('div', 'st-grid');
      g.style.bottom = `${(100 * v) / top}%`;
      g.appendChild(el('span', 'st-grid-label', v ? duration(v) : '0'));
      plot.appendChild(g);
    }
    const cols = el('div', 'st-cols');
    const tip = el('div', 'st-tip');
    tip.hidden = true;
    const show = (col, x) => {
      tip.replaceChildren(el('strong', '', shortDate(x.date, { weekday: 'short', day: 'numeric', month: 'short' })), el('span', 'st-tip-total', duration(x.total)));
      for (const c of CATEGORIES) {
        if (!x.values[c.id]) continue;
        const row = el('span', 'st-tip-row');
        row.append(swatch(c.id), el('span', '', c.label), el('span', 'st-tip-v', duration(x.values[c.id])));
        tip.appendChild(row);
      }
      tip.hidden = false;
      const r = col.getBoundingClientRect();
      const p = chart.getBoundingClientRect();
      const left = r.left - p.left + r.width / 2;
      tip.style.left = `${Math.min(Math.max(left, 80), p.width - 80)}px`;
    };
    const hideTip = () => (tip.hidden = true);
    days.forEach((x, i) => {
      const col = el('div', 'st-col');
      col.dataset.date = x.date;
      if (x.date === d.today) col.classList.add('today');
      if (x.total) {
        col.tabIndex = 0;
        col.setAttribute('aria-label', `${shortDate(x.date)}: ${duration(x.total)}`);
        const stack = el('div', 'st-stack');
        stack.style.height = `${(100 * x.total) / top}%`;
        for (const c of CATEGORIES) {
          const v = x.values[c.id];
          if (!v) continue;
          const seg = el('span', 'st-seg');
          seg.style.flexGrow = String(v);
          seg.style.background = c.color;
          stack.appendChild(seg);
        }
        col.appendChild(stack);
        col.addEventListener('pointerenter', () => show(col, x));
        col.addEventListener('focus', () => show(col, x));
        col.addEventListener('pointerleave', hideTip);
        col.addEventListener('blur', hideTip);
      }
      cols.appendChild(col);
      if (i % 7 === days.length % 7 || i === days.length - 1) col.dataset.label = i === days.length - 1 ? 'Today' : shortDate(x.date);
    });
    plot.appendChild(cols);
    chart.append(plot, tip);
    card.appendChild(chart);

    const legend = el('ul', 'st-legend st-legend-inline');
    for (const c of CATEGORIES) {
      if (!days.some((x) => x.values[c.id])) continue;
      const li = el('li');
      li.append(swatch(c.id), el('span', '', c.label));
      legend.appendChild(li);
    }
    card.appendChild(legend);

    const det = el('details', 'st-table');
    det.appendChild(el('summary', '', 'Show as a table'));
    const table = el('table', 'st-tbl');
    const thead = el('tr');
    thead.append(el('th', '', 'Day'), ...CATEGORIES.map((c) => el('th', 'num', c.label)), el('th', 'num', 'Total'));
    table.appendChild(thead);
    for (const x of days.filter((y) => y.total).reverse()) {
      const tr = el('tr');
      tr.append(el('td', '', shortDate(x.date)), ...CATEGORIES.map((c) => el('td', 'num', x.values[c.id] ? duration(x.values[c.id]) : '')), el('td', 'num', duration(x.total)));
      table.appendChild(tr);
    }
    det.appendChild(table);
    card.appendChild(det);
    return card;
  }

  /** Each activity in the period, largest first, with its main openings / courses / drills. */
  _breakdown(sum) {
    const card = el('section', 'dash-card st-break');
    card.setAttribute('aria-labelledby', 'st-break-h');
    const h = el('h3', 'dash-h', 'By activity');
    h.id = 'st-break-h';
    card.appendChild(h);
    if (!sum.breakdown.length) {
      card.appendChild(el('p', 'meta', 'Nothing in this period yet.'));
      return card;
    }
    const list = el('ul', 'st-acts');
    const top = sum.breakdown[0].seconds;
    for (const b of sum.breakdown) {
      const li = el('li', 'st-act');
      li.dataset.activity = b.activity;
      const name = el('div', 'st-act-name');
      name.append(swatch(b.category), el('span', '', ACTIVITIES[b.activity] ?? b.activity), el('span', 'meta', CAT[b.category]?.label ?? b.category));
      const time = el('div', 'st-act-time');
      time.append(el('span', '', duration(b.seconds)), el('span', 'meta', share(b.seconds, sum.total)));
      const meter = el('div', 'st-act-meter');
      const fill = el('span');
      fill.style.width = `${(100 * b.seconds) / top}%`;
      meter.appendChild(fill);
      li.append(name, time, meter);
      if (b.details.length) {
        const shown = b.details.slice(0, 4).map((x) => `${detailName(b.activity, x.detail)} ${duration(x.seconds)}`);
        if (b.details.length > 4) shown.push(`+${b.details.length - 4} more`);
        li.appendChild(el('div', 'meta st-act-details', shown.join(' · ')));
      }
      list.appendChild(li);
    }
    card.appendChild(list);
    return card;
  }
}
