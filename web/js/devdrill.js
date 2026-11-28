// Deviation drill on the board: due deviation reviews first, then games along your lines in which
// the opponent may leave your repertoire. You just play; the game stops after your reply to the
// deviation (or at the end of the line). Your book moves count as a partial review of the line
// (mistakes count, clean runs change nothing); each deviation faced is kept (Dashboard ›
// Deviations), and misses get their own schedule.

import { api } from './api.js';
import { START_FEN } from './game.js';
import {
  COUNTS, DeviationGame, MISS, VERDICT_TEXT, candidates, epd, lineFens, pickDeviation, planGame, summaryText, verdict, verdictSentence,
} from './deviation-core.js';
import { DEEP, GOOD_LOSS, MoveChecker, afterMove, isGood, sanOf } from './move-judge.js';
import { formDialog, plural, store, toast } from './ui.js';

const $ = (id) => document.getElementById(id);
const OPPONENT_DELAY_MS = 450;
const PREP = { multipv: 6, movetime: 700 }; // their candidate deviations
const TRAP = { multipv: 3, movetime: 500 }; // is your usual reply bad after one?

export class DeviationDrill {
  /**
   * @param {object} deps
   * @param {import('./game.js').Game} deps.game
   * @param {import('./board.js').BoardView} deps.board
   * @param {() => void} deps.render
   * @param {(active: boolean) => void} deps.onModeChange
   */
  constructor({ game, board, render, onModeChange }) {
    Object.assign(this, { game, board, render, onModeChange });
    this.data = null; // the session from the server
    this.queue = []; // [{type: 'review', item} | {type: 'game', line}]
    this.index = 0;
    this.current = null; // {type, item?, g?: DeviationGame, prep?: Promise}
    this.results = [];
    this.busy = false;
    this.timer = null;
    this.rng = Math.random; // tests replace it
    this.checker = new MoveChecker();
    this.el = {
      box: $('devdrill'),
      title: $('devdrill-title'),
      progress: $('devdrill-progress'),
      message: $('devdrill-message'),
      stop: $('devdrill-stop'),
      end: $('devdrill-end'),
      result: $('devdrill-result'),
      next: $('devdrill-next'),
      summary: $('devdrill-summary'),
      summaryText: $('devdrill-summary-text'),
      done: $('devdrill-done'),
    };
    this.el.stop.addEventListener('click', () => this.stop());
    this.el.done.addEventListener('click', () => this.stop());
    this.el.next.addEventListener('click', () => this.next());
  }

  get active() {
    return this.data !== null;
  }

  canMove() {
    const c = this.current;
    if (!c || this.busy || c.answered) return false;
    if (c.type === 'review') return true;
    return c.g.isUserTurn();
  }

  // ---- starting ------------------------------------------------------------------------

  /** Ask for the branch and number of games, then start. */
  async setup({ opening, tags = [], tag = null }) {
    if (!opening) return false;
    const saved = store.get('devDrillSettings', {});
    const scopes = [['opening', opening.name]];
    for (const t of tags) scopes.push([`tag:${t.id}`, `${opening.name} › ${t.name}`]);
    const values = await formDialog({
      title: 'Deviation drill',
      message:
        'The app plays your lines and sometimes leaves your repertoire. Spot it and find a good reply (within 5% of the engine’s best). ' +
        'The game stops after your reply. Deviations you miss come back for review.',
      fields: [
        { name: 'scope', label: 'Lines from', type: 'select', options: scopes, value: tag ? `tag:${tag.id}` : 'opening' },
        { name: 'count', label: 'Games', type: 'select', options: COUNTS.map((n) => [n, `${n} games`]), value: saved.count ?? 10 },
      ],
      submit: 'Start',
    });
    if (!values) return false;
    store.set('devDrillSettings', { count: Number(values.count) });
    const t = tags.find((x) => `tag:${x.id}` === values.scope);
    let data;
    try {
      data = await api.deviationDrill(opening.id, { tagId: t?.id ?? null, count: Number(values.count) });
    } catch (err) {
      toast(err.message, 'error');
      return false;
    }
    if (!data.games.length && !data.due.length) {
      toast(`No lines long enough to drill in ${t ? `${opening.name} › ${t.name}` : opening.name}.`);
      return false;
    }
    this.start(data, t ? `${opening.name} › ${t.name}` : opening.name);
    return true;
  }

  start(data, label = data.opening.name) {
    this.data = data;
    this.queue = [...data.due.map((item) => ({ type: 'review', item })), ...data.games.map((line) => ({ type: 'game', line }))];
    this.index = 0;
    this.results = [];
    this.el.title.textContent = `Deviation drill: ${label}`;
    this.el.box.hidden = false;
    this.el.summary.hidden = true;
    this.board.setOrientation(data.opening.color);
    this.onModeChange(true);
    this._begin();
  }

  stop() {
    clearTimeout(this.timer);
    this.checker.stop();
    this.data = null;
    this.current = null;
    this.busy = false;
    this._arrows([]);
    this.el.box.hidden = true;
    this.onModeChange(false);
    this.render();
  }

  next() {
    this.index += 1;
    if (this.index >= this.queue.length) this._summary();
    else this._begin();
  }

  // ---- one game or review ---------------------------------------------------------------

  _begin() {
    clearTimeout(this.timer);
    const q = this.queue[this.index];
    const color = this.data.opening.color;
    this.el.end.hidden = true;
    this._arrows([]);
    const reviews = this.data.due.length;
    this.el.progress.textContent =
      q.type === 'review'
        ? `Review ${this.index + 1} of ${reviews}: a deviation you missed before`
        : `Game ${this.index - reviews + 1} of ${this.queue.length - reviews}`;
    if (q.type === 'review') {
      this.current = { type: 'review', item: q.item };
      this.game.load(START_FEN);
      for (const u of q.item.moves) this.game.playUci(u);
      this._message(`They’ve just played ${q.item.sans.at(-1)}. Your move.`);
      this.render();
      return;
    }
    const ply = planGame(q.line.moves, color, this.rng);
    const g = new DeviationGame(q.line, color, ply);
    const c = { type: 'game', g, fens: lineFens(q.line.moves) };
    c.prep = ply ? this._prepare(c, ply) : Promise.resolve(null);
    this.current = c;
    this.game.load(START_FEN);
    this._message('');
    this.render();
    this._continue();
  }

  /** Find their deviation at `ply` with the engine (and the explorer's popular moves). */
  async _prepare(c, ply) {
    const color = this.data.opening.color;
    const fen = c.fens[ply - 1];
    const key = epd(fen);
    const book = c.g.line.moves[ply - 1];
    const usual = c.g.line.moves[ply]?.uci ?? null; // your reply to the book move
    const r = await this.checker.lines(fen, PREP);
    if (!r || this.current !== c) return null;
    const cands = candidates({ fen, lines: r.lines, explorer: this.data.explorer[key] ?? [], prepared: this.data.theirs[key] ?? [], bookUci: book.uci });
    for (const cand of cands) {
      const after = afterMove(fen, cand.uci);
      cand.fen = after.fen;
      if (usual && sanOf(after.fen, usual)) {
        const j = await this.checker.check(after.fen, usual, color, TRAP);
        if (this.current !== c) return null;
        cand.trap = Boolean(j && j.loss >= GOOD_LOSS);
      }
    }
    const pick = pickDeviation(cands, this.rng);
    return pick ? { ...pick, ply, bookUci: book.uci, bookSan: book.san, usualUci: usual, usualSan: usual ? c.g.line.moves[ply].san : null } : null;
  }

  /** Their moves until it's your turn, the deviation comes, or the line ends. */
  async _continue() {
    const c = this.current;
    if (!c || c.type !== 'game') return;
    const g = c.g;
    if (g.over) return this._endGame();
    if (g.isUserTurn()) {
      this._message(g.ply === 0 ? `You play ${g.color}. Your move.` : 'Your move.');
      this.render();
      return;
    }
    if (g.theirTurn() === 'deviate') {
      this.busy = true;
      this._message('Opponent is thinking…');
      const dev = await c.prep;
      this.busy = false;
      if (this.current !== c) return;
      if (!dev) g.noDeviation(); // nothing suitable found: stay in book
      else {
        this.timer = setTimeout(() => {
          if (this.current !== c) return;
          g.deviate(dev);
          this.game.playUci(dev.uci);
          this._message('Your move.');
          this.render();
        }, OPPONENT_DELAY_MS);
        return;
      }
    }
    this.timer = setTimeout(() => {
      if (this.current !== c) return;
      this.game.playUci(g.expected().uci);
      g.playBook();
      this.render();
      this._continue();
    }, OPPONENT_DELAY_MS);
  }

  /** Called by the page when you drop a piece. */
  async onUserMove(from, to, promotion) {
    const c = this.current;
    if (!this.canMove()) return this.render();
    const uci = `${from}${to}${promotion ?? ''}`;
    if (c.type === 'review') return this._answer(c, uci, from, to, promotion);
    const g = c.g;
    if (g.deviated) return this._answer(c, uci, from, to, promotion);
    const fen = this.game.fen();
    const expected = g.expected();
    const r = g.tryBook(uci, this.data.mine[epd(fen)] ?? []);
    if (r.ok) {
      this._arrows([]);
      this.game.play(from, to, promotion);
      this.render();
      if (r.branch) {
        this._message('That’s another of your moves here, so this game ends: your repertoire takes it from here.');
        return this._endGame();
      }
      return this._continue();
    }
    this.render();
    this._arrows([{ orig: expected.uci.slice(0, 2), dest: expected.uci.slice(2, 4), brush: 'red' }]);
    this._message(`Not your line: you play ${expected.san} here (shown). It counts against the line.`, 'wrong');
    document.dispatchEvent(new CustomEvent('mpct:sound', { detail: 'wrong' }));
    const attempt = g.attempts.at(-1);
    c.checks = [...(c.checks ?? []), this.checker.check(fen, uci, g.color).then((j) => {
      if (!j || this.current !== c) return;
      attempt.loss = j.loss;
      if (isGood(j.loss) && g.attempts.at(-1) === attempt) {
        this._message(`Good move (within 5% of the best), but not your line: you play ${expected.san} here (shown). It counts against the line.`, 'wrong good-alt');
      }
    })];
  }

  /** Your reply to the deviation (in a game, or a review): judge it, confirm a miss with a deeper search. */
  async _answer(c, uci, from, to, promotion) {
    const color = this.data.opening.color;
    const fen = this.game.fen();
    const replySan = sanOf(fen, uci);
    if (!replySan) return this.render();
    c.answered = true;
    this.game.play(from, to, promotion);
    this.render();
    this.busy = true;
    this._message('Checking your move…');
    let j = await this.checker.check(fen, uci, color);
    if (j && !isGood(j.loss)) j = (await this.checker.check(fen, uci, color, DEEP)) ?? j; // confirm before calling it a miss
    this.busy = false;
    if (this.current !== c) return;
    if (!j) {
      this._message('Couldn’t check that move with the engine, so it isn’t counted.');
      return c.type === 'review' ? this._showEnd('') : this._endGame();
    }
    const repertoire = this.data.mine[epd(fen)] ?? [];
    const inRepertoire = repertoire.includes(uci);
    const loss = inRepertoire ? 0 : j.loss; // your repertoire's move by another move order counts as right
    const dev = c.type === 'review' ? c.item : c.g.deviated;
    const usualUci = c.type === 'review' ? c.item.usual_uci : dev.usualUci;
    const v = verdict(uci, usualUci && sanOf(fen, usualUci) ? usualUci : null, loss);
    const text = verdictSentence(v, {
      deviationSan: c.type === 'review' ? c.item.sans.at(-1) : dev.san,
      bookSan: c.type === 'review' ? c.item.book_san : dev.bookSan,
      usualSan: c.type === 'review' ? c.item.usual_san : dev.usualSan,
      replySan,
      bestSan: j.best.san,
      loss,
      repertoireSans: repertoire.filter((u) => u !== uci).map((u) => sanOf(fen, u)),
    });
    if (j.best.uci !== uci) this._arrows([{ orig: j.best.uci.slice(0, 2), dest: j.best.uci.slice(2, 4), brush: 'green' }]);
    try {
      if (c.type === 'review') {
        const saved = await api.reviewDeviation(c.item.id, { reply_uci: uci, reply_loss: loss, best_uci: j.best.uci });
        this.results.push({ type: 'review', verdict: saved.verdict });
      } else {
        await api.recordDeviation({
          opening_id: this.data.opening.id,
          line_id: c.g.line.id,
          moves: this.game.moves.slice(0, -1).map((m) => m.uci),
          book_uci: dev.bookUci,
          usual_uci: dev.usualUci,
          best_uci: j.best.uci,
          reply_uci: uci,
          reply_loss: loss,
        });
        c.verdict = v;
      }
    } catch (err) {
      toast(`Not saved: ${err.message}`, 'error');
    }
    document.dispatchEvent(new CustomEvent('mpct:sound', { detail: MISS.has(v) ? 'wrong' : 'success' }));
    if (c.type === 'review') return this._showEnd(text, !MISS.has(v));
    return this._endGame(text, !MISS.has(v));
  }

  /** Save the line's partial review, record the result, show the end card. */
  async _endGame(text = null, good = true) {
    const c = this.current;
    const g = c.g;
    if (c.checks?.length) await Promise.race([Promise.all(c.checks), new Promise((r) => setTimeout(r, 4000))]);
    if (this.current !== c) return;
    const rv = g.review();
    let lineText = '';
    if (rv) {
      try {
        const saved = await api.recordReview(rv.lineId, false, rv.attempts, { toPly: rv.toPly });
        if (g.mistakes) lineText = ` ${plural(g.mistakes, 'mistake')} in your line: it’s back to stage ${saved.streak}.`;
      } catch (err) {
        lineText = ` (Line not saved: ${err.message})`;
      }
    }
    if (this.current !== c) return;
    this.results.push({ type: g.deviated ? 'deviation' : 'book', verdict: c.verdict, mistakes: g.mistakes });
    if (text === null) text = g.offBranch ? this.el.message.textContent : g.mistakes ? '✗ No deviation this time.' : '✓ No deviation this time: you stayed in your line to the end.';
    this._showEnd(text + lineText, good && !g.mistakes);
  }

  _showEnd(text, good = true) {
    this._message('');
    this.el.result.textContent = text;
    this.el.result.className = `train-result ${good ? 'good' : 'bad'}`;
    this.el.next.textContent = this.index + 1 >= this.queue.length ? 'Finish' : 'Next';
    this.el.end.hidden = false;
    this.el.next.focus();
  }

  _summary() {
    this.current = null;
    this.el.end.hidden = true;
    this._arrows([]);
    this.el.progress.textContent = 'Session complete';
    this._message('');
    this.el.summaryText.textContent = `${summaryText(this.results)} Deviations you faced are on the Dashboard under Deviations.`;
    this.el.summary.hidden = false;
    this.el.done.focus();
  }

  _arrows(shapes) {
    this.board.setLayer('hint', shapes);
  }

  _message(text, kind = '') {
    this.el.message.textContent = text;
    this.el.message.className = `train-message ${kind}`;
  }
}

export { VERDICT_TEXT };
