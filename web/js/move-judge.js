// Judging a move against the engine: how much winning chance it gives away compared with
// the best move. Pure helpers (unit tested) plus MoveChecker, which runs the engine.
//
// A move is "good" when it gives away less than GOOD_LOSS win% (Lichess's curve). Used by
// training ("good move, but not your line") and the deviation drill.

import { Chess } from '../vendor/chess.js/chess.js';
import { Engine } from './engine.js';
import { winPct } from './practical-core.js';

export const GOOD_LOSS = 5;
export const QUICK = { multipv: 4, movetime: 700 };
export const DEEP = { multipv: 4, movetime: 2500 }; // to confirm a verdict that would be a miss

/** FEN after a UCI move, or null if it's illegal. Also its SAN. */
export function afterMove(fen, uci) {
  try {
    const c = new Chess(fen);
    const m = c.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] });
    return { fen: c.fen(), san: m.san };
  } catch {
    return null;
  }
}

/** SAN of a UCI move in a position ('' if illegal). */
export const sanOf = (fen, uci) => afterMove(fen, uci)?.san ?? '';

/**
 * From the engine's top lines in a position (White-POV scores, `pv` UCIs) and, if the move isn't
 * among them, the score after it (`scoreAfter`, White-POV), the move's loss for `color`:
 *   {best: {uci, win}, win, loss} or null when it can't be scored.
 */
export function judge(lines, uci, color, scoreAfter = null) {
  const ranked = (lines ?? [])
    .filter((l) => l?.score && l.pv?.length)
    .map((l) => ({ uci: l.pv[0], win: winPct(l.score, color) }))
    .sort((a, b) => b.win - a.win);
  const best = ranked[0];
  if (!best) return null;
  const mine = ranked.find((l) => l.uci === uci);
  let win = mine?.win;
  if (win == null && scoreAfter) win = winPct(scoreAfter, color);
  if (win == null) return null;
  return { best, win, loss: Math.max(0, Math.round((best.win - win) * 10) / 10) };
}

export const isGood = (loss) => loss != null && loss < GOOD_LOSS;

/** Runs the engine for judging moves, one position at a time. */
export class MoveChecker {
  constructor() {
    this.engine = null;
    this.queue = Promise.resolve();
  }

  /**
   * The engine's top lines in a position (for picking deviations too). Resolves to
   * {depth, lines} or null.
   */
  lines(fen, opts = QUICK) {
    return this._run((engine) => engine.evaluate(fen, opts));
  }

  /** Judge `uci` in `fen` for `color`: {best: {uci, san, win}, win, loss} or null. */
  check(fen, uci, color, opts = QUICK) {
    return this._run(async (engine) => {
      const r = await engine.evaluate(fen, opts);
      if (!r) return null;
      let scoreAfter = null;
      if (!r.lines.some((l) => l.pv?.[0] === uci)) {
        const next = afterMove(fen, uci);
        if (!next) return null;
        const after = await engine.evaluate(next.fen, { multipv: 1, movetime: Math.round(opts.movetime * 0.7) });
        scoreAfter = after?.lines?.[0]?.score ?? (new Chess(next.fen).isCheckmate() ? { mate: color === 'white' ? 1 : -1 } : null);
        if (!scoreAfter && new Chess(next.fen).isDraw()) scoreAfter = { cp: 0 };
      }
      const j = judge(r.lines, uci, color, scoreAfter);
      if (j) j.best.san = sanOf(fen, j.best.uci);
      return j;
    });
  }

  stop() {
    this.engine?.terminate();
    this.engine = null;
  }

  _run(fn) {
    const job = this.queue.then(async () => {
      this.engine ??= new Engine({ onUpdate: () => {}, onStatus: () => {} });
      try {
        return await fn(this.engine);
      } catch {
        return null;
      }
    });
    this.queue = job.catch(() => null);
    return job;
  }
}
