// The Stats tab's numbers, without the browser: periods, daily totals and breakdowns from the
// server's rows ({date, category, activity, detail, seconds, sessions}, dates as YYYY-MM-DD).

/** In stacking and legend order; colours checked for dark mode (distinct with colour blindness too). */
export const CATEGORIES = [
  { id: 'openings', label: 'Openings', color: '#3987e5' },
  { id: 'tactics', label: 'Tactics', color: '#d95926' },
  { id: 'endgames', label: 'Endgames', color: '#199e70' },
  { id: 'strategy', label: 'Strategy', color: '#c98500' },
  { id: 'games', label: 'Games', color: '#d55181' },
  { id: 'analysis', label: 'Analysis', color: '#008300' },
];

export const ACTIVITIES = {
  'opening-training': 'Opening training',
  'position-drill': 'Position drills',
  'deviation-drill': 'Deviation drill',
  repertoire: 'Repertoire & board',
  dashboard: 'Dashboard',
  wild: 'Wild',
  practical: 'Practical choices',
  'puzzles-rated': 'Rated puzzles',
  'puzzles-mine': 'Puzzles from your games',
  woodpecker: 'Woodpecker',
  course: 'Courses',
  'endgame-drill': 'Endgame drills',
  play: 'Playing the engine',
  'engine-review': 'Engine reviews',
  'game-study': 'Studying games',
  'games-list': 'Games list',
  analysis: 'Free analysis',
};

export const PERIODS = [
  { id: 'today', label: 'Today', days: 1 },
  { id: 'week', label: '7 days', days: 7 },
  { id: 'month', label: '30 days', days: 30 },
  { id: 'all', label: 'All time', days: null },
];

/** YYYY-MM-DD plus n days. */
export function addDays(date, n) {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/** First day of a period ending today (null: all time). */
export function periodStart(today, period) {
  const p = PERIODS.find((x) => x.id === period);
  return p?.days ? addDays(today, 1 - p.days) : null;
}

const inPeriod = (row, from, today) => (!from || row.date >= from) && row.date <= today;

/**
 * Totals for a period: total seconds, seconds per category, and a breakdown per activity
 * (largest first) with its details (an opening, a course, a drill), largest first.
 */
export function summarize(rows, today, period) {
  const from = periodStart(today, period);
  const byCategory = Object.fromEntries(CATEGORIES.map((c) => [c.id, 0]));
  const acts = new Map();
  let total = 0;
  for (const r of rows) {
    if (!inPeriod(r, from, today)) continue;
    total += r.seconds;
    byCategory[r.category] = (byCategory[r.category] ?? 0) + r.seconds;
    const k = `${r.category}|${r.activity}`;
    if (!acts.has(k)) acts.set(k, { category: r.category, activity: r.activity, seconds: 0, sessions: 0, details: new Map() });
    const a = acts.get(k);
    a.seconds += r.seconds;
    a.sessions += r.sessions;
    if (r.detail) a.details.set(r.detail, (a.details.get(r.detail) ?? 0) + r.seconds);
  }
  const breakdown = [...acts.values()]
    .map((a) => ({
      ...a,
      details: [...a.details].map(([detail, seconds]) => ({ detail, seconds })).sort((x, y) => y.seconds - x.seconds),
    }))
    .sort((x, y) => y.seconds - x.seconds);
  return { total, byCategory, breakdown };
}

/** One entry per day for the last `days` days (oldest first): {date, total, values: {category: seconds}}. */
export function daily(rows, today, days = 30) {
  const from = addDays(today, 1 - days);
  const out = [];
  const index = new Map();
  for (let i = 0; i < days; i++) {
    const date = addDays(from, i);
    const d = { date, total: 0, values: Object.fromEntries(CATEGORIES.map((c) => [c.id, 0])) };
    index.set(date, d);
    out.push(d);
  }
  for (const r of rows) {
    const d = index.get(r.date);
    if (!d) continue;
    d.values[r.category] = (d.values[r.category] ?? 0) + r.seconds;
    d.total += r.seconds;
  }
  return out;
}

/** 3725 → "1h 02m", 840 → "14m", 42 → "42s", 0 → "0m". */
export function duration(seconds) {
  const s = Math.round(seconds);
  if (s <= 0) return '0m';
  if (s < 60) return `${s}s`;
  const m = Math.round(s / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  return `${h}h ${String(m % 60).padStart(2, '0')}m`;
}

/** Share of a total as a whole percentage ("<1%" for a sliver, "" for nothing). */
export function share(part, total) {
  if (!total || !part) return '';
  const p = (100 * part) / total;
  return p < 1 ? '<1%' : `${Math.round(p)}%`;
}

/** Nice round top for an axis of hours/minutes: a value ≥ max in seconds, with its tick step. */
export function axisTop(maxSeconds) {
  const steps = [600, 900, 1800, 3600, 5400, 7200, 10800, 14400, 21600];
  for (const step of steps) if (maxSeconds <= step * 4) return { top: Math.max(step, Math.ceil(maxSeconds / step) * step), step };
  const step = 3600 * Math.ceil(maxSeconds / 4 / 3600);
  return { top: step * 4, step };
}

// ---- recall by stage (opening lines' due reviews, from GET /api/recall) ----

export const RECALL_MIN_REVIEWS = 20; // fewer than this and the rate means little
export const RECALL_TOLERANCE = 0.05; // actual within this of FSRS's prediction: as predicted
export const RETENTIONS = [0.8, 0.85, 0.9, 0.95];
export const MAX_WAITS = [30, 60, 90, 180, 365];

export const RECALL_PERIODS = [
  { id: '90', label: '90 days', days: 90 },
  { id: 'all', label: 'All time', days: null },
];

/** "1 day", "3 days", "2 months"… for a stage's wait. */
export function waitText(days) {
  if (days === 0) return 'first review';
  if (days >= 30 && days % 30 === 0) return days === 30 ? '1 month' : `${days / 30} months`;
  return days === 1 ? '1 day' : `${days} days`;
}

/**
 * What a stage's numbers say: how the reviews FSRS predicted went, against its prediction.
 * Stage 0 is a line's first review (nothing to predict from).
 * → {rate (all its reviews, 0-1 or null), predicted, actual (the predicted ones), verdict:
 *    'none'|'first'|'few'|'low'|'right'|'high', text}
 */
export function recallVerdict(row) {
  const rate = row.reviews ? row.correct / row.reviews : null;
  const predicted = row.predicted ?? null;
  const actual = row.predicted_reviews ? row.predicted_correct / row.predicted_reviews : null;
  const base = { rate, predicted, actual };
  if (!row.reviews) return { ...base, verdict: 'none', text: 'No reviews yet' };
  if (row.stage === 0) return { ...base, verdict: 'first', text: 'First go at new lines' };
  if ((row.predicted_reviews ?? 0) < RECALL_MIN_REVIEWS) return { ...base, verdict: 'few', text: `Too few to tell (under ${RECALL_MIN_REVIEWS})` };
  if (actual < predicted - RECALL_TOLERANCE) return { ...base, verdict: 'low', text: 'Lower than predicted' };
  if (actual > predicted + RECALL_TOLERANCE) return { ...base, verdict: 'high', text: 'Higher than predicted' };
  return { ...base, verdict: 'right', text: 'As predicted' };
}

/** What a stage label means: how long FSRS expects the line to stay remembered (to 90%). */
export const STAGE_RANGES = ['new / under a day', '1–3 days', '3–7 days', '1–2 weeks', '2–4 weeks', '1–2 months', '2 months +'];
export const stageRange = (stage) => STAGE_RANGES[Math.min(Math.max(stage, 0), STAGE_RANGES.length - 1)];

/** Whole percentage, or an en dash for nothing. */
export const pct = (rate) => (rate == null ? '–' : `${Math.round(rate * 100)}%`);
