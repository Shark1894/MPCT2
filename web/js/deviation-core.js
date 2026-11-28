// Deviation drill rules. Pure logic, no DOM or engine, so it can be unit tested in Node.
//
// Each game follows one of your lines. In about half of them the opponent leaves your
// repertoire at a random point (not their first move): a move you haven't prepared for, taken
// from the explorer's popular moves and the engine's plausible ones, favouring autopilot traps
// (moves after which your usual reply gives away GOOD_LOSS win% or more). You just play; the
// game stops after your reply to the deviation, or at the end of the line.

import { Chess } from '../vendor/chess.js/chess.js';
import { GOOD_LOSS } from './move-judge.js';
import { winPct } from './practical-core.js';

export const DEVIATE_SHARE = 0.5; // share of games with a deviation
export const MIN_DEVIATION_PLY = 3; // not their very first move
export const PLAUSIBLE_LOSS = 12; // their deviation gives away at most this much
export const MAX_CANDIDATES = 4;
export const TRAP_WEIGHT = 3;
export const COUNTS = [5, 10, 20];

/** Position key as the server writes it (python-chess EPD = FEN's first four fields). */
export const epd = (fen) => fen.split(' ').slice(0, 4).join(' ');

const other = (color) => (color === 'white' ? 'black' : 'white');
export const userPlies = (ply, color) => (ply % 2 === 1) === (color === 'white');

/** FEN before each ply of a line: fens[i] is the position before moves[i]. */
export function lineFens(moves, startFen = undefined) {
  const c = new Chess(startFen);
  const out = [];
  for (const m of moves) {
    out.push(c.fen());
    c.move({ from: m.uci.slice(0, 2), to: m.uci.slice(2, 4), promotion: m.uci[4] });
  }
  out.push(c.fen());
  return out;
}

/** The opponent's plies in a line where a deviation may come (ply ≥ MIN_DEVIATION_PLY). */
export function deviationPlies(moves, color) {
  return moves.filter((m) => m.ply >= MIN_DEVIATION_PLY && !userPlies(m.ply, color)).map((m) => m.ply);
}

/** Whether this game has a deviation, and where (null: none). */
export function planGame(moves, color, rng = Math.random) {
  const plies = deviationPlies(moves, color);
  if (!plies.length || rng() >= DEVIATE_SHARE) return null;
  return plies[Math.floor(rng() * plies.length)];
}

/**
 * Their candidate deviations in a position where they're to move (`fen`): the engine's lines
 * (White-POV scores) within PLAUSIBLE_LOSS of their best, and the explorer's popular moves;
 * never a move you've prepared for (`prepared`) or the line's own move.
 * → [{uci, san, source: 'engine'|'explorer', share?}] (popular first), at most MAX_CANDIDATES.
 */
export function candidates({ fen, lines = [], explorer = [], prepared = [], bookUci }) {
  const them = fen.split(' ')[1] === 'w' ? 'white' : 'black';
  const skip = new Set([...prepared, bookUci]);
  const legal = new Map(new Chess(fen).moves({ verbose: true }).map((m) => [m.from + m.to + (m.promotion ?? ''), m.san]));
  const out = [];
  const seen = new Set();
  for (const m of explorer) {
    if (skip.has(m.uci) || seen.has(m.uci) || !legal.has(m.uci)) continue;
    seen.add(m.uci);
    out.push({ uci: m.uci, san: legal.get(m.uci), source: 'explorer', share: m.share });
  }
  const ranked = lines
    .filter((l) => l?.score && l.pv?.length)
    .map((l) => ({ uci: l.pv[0], win: winPct(l.score, them) }))
    .sort((a, b) => b.win - a.win);
  const best = ranked[0]?.win;
  for (const l of ranked) {
    if (skip.has(l.uci) || seen.has(l.uci) || !legal.has(l.uci) || best - l.win > PLAUSIBLE_LOSS) continue;
    seen.add(l.uci);
    out.push({ uci: l.uci, san: legal.get(l.uci), source: 'engine' });
  }
  return out.slice(0, MAX_CANDIDATES);
}

/** Pick one candidate, autopilot traps TRAP_WEIGHT times as likely. */
export function pickDeviation(cands, rng = Math.random) {
  if (!cands.length) return null;
  const weights = cands.map((c) => (c.trap ? TRAP_WEIGHT : 1));
  let x = rng() * weights.reduce((a, b) => a + b, 0);
  for (let i = 0; i < cands.length; i++) {
    x -= weights[i];
    if (x < 0) return cands[i];
  }
  return cands.at(-1);
}

/** Verdict on your reply to a deviation (as the server works it out). */
export function verdict(replyUci, usualUci, loss) {
  const usual = Boolean(usualUci) && replyUci === usualUci;
  if (loss < GOOD_LOSS) return usual ? 'lucky' : 'spotted';
  return usual ? 'autopilot' : 'wrong';
}

export const MISS = new Set(['autopilot', 'wrong']);

export const VERDICT_TEXT = {
  spotted: 'Spotted',
  lucky: 'Same move works',
  autopilot: 'Autopilot',
  wrong: 'Missed',
};

/** The result card's sentence for a deviation answered. */
export function verdictSentence(v, { deviationSan, bookSan, usualSan, replySan, bestSan, loss, repertoireSans = [] }) {
  const lost = `${Math.round(loss)}%`;
  const rep = repertoireSans.length ? ` (This position is in your repertoire by another move order: you play ${repertoireSans.join(' or ')}.)` : '';
  switch (v) {
    case 'spotted':
      return `✓ Spotted: ${deviationSan} wasn’t ${bookSan}, and ${replySan} is a good answer${replySan === bestSan ? ' (the engine’s best)' : `; the engine’s best is ${bestSan}`}.${rep}`;
    case 'lucky':
      return `✓ Same move works: ${deviationSan} instead of ${bookSan}, and your usual ${usualSan} is right here too${usualSan === bestSan ? ' (the engine’s best)' : `. The engine’s best is ${bestSan}`}.${rep}`;
    case 'autopilot':
      return `✗ Autopilot: they played ${deviationSan}, not ${bookSan}, and your usual ${usualSan} gives away ${lost} here. Better: ${bestSan}.${rep}`;
    default:
      return `✗ ${deviationSan} instead of ${bookSan}: ${replySan} gives away ${lost}. Better: ${bestSan}.${rep}`;
  }
}

/** End-of-session summary. results: [{type: 'deviation'|'book'|'review', verdict?, mistakes}]. */
export function summaryText(results) {
  const games = results.filter((r) => r.type !== 'review');
  const devs = games.filter((r) => r.type === 'deviation');
  const reviews = results.filter((r) => r.type === 'review');
  const count = (list, v) => list.filter((r) => r.verdict === v).length;
  const parts = [];
  if (reviews.length) parts.push(`${reviews.length} ${reviews.length === 1 ? 'review' : 'reviews'}: ${reviews.filter((r) => !MISS.has(r.verdict)).length} right`);
  if (games.length) {
    const g = `${games.length} ${games.length === 1 ? 'game' : 'games'}, ${devs.length} ${devs.length === 1 ? 'deviation' : 'deviations'}`;
    const v = ['spotted', 'lucky', 'autopilot', 'wrong'].filter((x) => count(devs, x)).map((x) => `${count(devs, x)} ${x === 'wrong' ? 'missed' : x === 'lucky' ? 'same move worked' : x}`);
    parts.push(v.length ? `${g}: ${v.join(', ')}` : g);
  }
  const mistakes = results.reduce((n, r) => n + (r.mistakes ?? 0), 0);
  if (mistakes) parts.push(`${mistakes} ${mistakes === 1 ? 'mistake' : 'mistakes'} in your own lines (they’ll come round again sooner)`);
  return parts.join('. ') + '.';
}

/**
 * One game: follows a line, judges your book moves, and knows when the deviation comes.
 * The controller plays the moves on the board and asks the engine.
 */
export class DeviationGame {
  constructor(line, color, deviationPly) {
    this.line = line;
    this.color = color;
    this.deviationPly = deviationPly; // null: no deviation this game
    this.ply = 0; // moves played
    this.attempts = []; // {ply, uci, loss?} your book moves tried
    this.wrongHere = 0;
    this.mistakes = 0;
    this.deviated = null; // {uci, san, ...} once they've deviated
    this.over = false;
    this.offBranch = false; // you played another of your moves: the line ends there
  }

  expected() {
    return this.line.moves[this.ply] ?? null;
  }

  isUserTurn() {
    if (this.over) return false;
    if (this.deviated) return true; // your reply to the deviation
    const m = this.expected();
    return Boolean(m) && userPlies(m.ply, this.color);
  }

  /** Their next move: 'book' (play expected()) or 'deviate' (time for the deviation). */
  theirTurn() {
    const m = this.expected();
    return m && m.ply === this.deviationPly ? 'deviate' : 'book';
  }

  playBook() {
    this.ply += 1;
    this.wrongHere = 0;
    if (!this.expected()) this.over = true;
  }

  deviate(dev) {
    this.deviated = dev;
  }

  /** A deviation that couldn't be found: carry on in book. */
  noDeviation() {
    this.deviationPly = null;
  }

  /**
   * Your move in book. `mine`: your repertoire's moves in this position (any line).
   * → {ok: true} | {ok: true, branch: true} (another of your moves: the game ends) | {ok: false}
   */
  tryBook(uci, mine = []) {
    const m = this.expected();
    this.attempts.push({ ply: m.ply, uci });
    if (uci === m.uci) {
      this.playBook();
      return { ok: true };
    }
    if (mine.includes(uci)) {
      this.attempts.pop(); // not a try at this line's move
      this.offBranch = true;
      this.over = true;
      return { ok: true, branch: true };
    }
    this.wrongHere += 1;
    this.mistakes += 1;
    return { ok: false };
  }

  /** The line review for your book moves: a partial review up to the last one you played. */
  review() {
    const solved = this.attempts.filter((a) => a.uci === this.line.moves[a.ply - 1]?.uci).map((a) => a.ply);
    if (!solved.length) return null;
    const toPly = Math.max(...solved);
    return { lineId: this.line.id, attempts: this.attempts.filter((a) => a.ply <= toPly), toPly };
  }
}
