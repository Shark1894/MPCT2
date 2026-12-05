// Training mode controller: connects a TrainingSession (rules) to the board, the
// game state and the training panel. The page routes board moves here while active.

import { api } from './api.js';
import { START_FEN } from './game.js';
import { MoveChecker, afterMove, isGood } from './move-judge.js';
import { TrainingSession } from './trainer.js';
import { confirmDialog, daysFromToday, plural, toast } from './ui.js';
import { memorySummary } from './memory-core.js';
import { showLineMemory } from './memory.js';

const $ = (id) => document.getElementById(id);
const OPPONENT_DELAY_MS = 450;

/** "1.d4 c6 2.e4 d5 3.Nc3" from SANs starting at move 1. */
function movetext(sans) {
  return sans.map((san, i) => (i % 2 === 0 ? `${i / 2 + 1}.${san}` : san)).join(' ');
}

function describeReviewDate(isoDate) {
  const days = daysFromToday(isoDate);
  if (days <= 0) return 'due again today';
  if (days === 1) return 'next review tomorrow';
  return `next review in ${days} days (${isoDate})`;
}

export class TrainingController {
  /**
   * @param {object} deps
   * @param {import('./game.js').Game} deps.game
   * @param {import('./board.js').BoardView} deps.board
   * @param {import('./repertoire.js').RepertoirePanel} deps.panel
   * @param {() => void} deps.render       redraw everything from game state
   * @param {(active: boolean) => void} deps.onModeChange
   * @param {(info: {side: string, opening: string, last: boolean}) => void} [deps.onContinue]
   *        "Play on vs engine" pressed at the end of a line
   */
  constructor({ game, board, panel, render, onModeChange, onContinue = () => {} }) {
    Object.assign(this, { game, board, panel, render, onModeChange, onContinue });
    this.session = null;
    this.checker = new MoveChecker(); // engine verdicts on wrong moves ("good, but not your line")
    this.checks = []; // pending verdicts for the current line
    this.busy = false; // waiting for the server (transposition lookup)
    this.alerts = []; // moves you keep playing instead that reached the threshold this session
    this.voice = null; // HandsFree, set by the page
    this.suspended = null; // a session put aside while playing on against the engine
    this.hintShapes = [];
    this.timer = null;
    this.el = {
      box: $('training'),
      title: $('train-title'),
      progress: $('train-progress'),
      message: $('train-message'),
      end: $('train-end'),
      result: $('train-result'),
      next: $('train-next'),
      retry: $('train-retry'),
      continue: $('train-continue'),
      stop: $('train-stop'),
      summary: $('train-summary'),
      done: $('train-done'),
      commentsNote: $('train-comments-note'),
      commentsNoteText: $('train-comments-note-text'),
      commentsShow: $('train-comments-show'),
      bookmark: $('train-bookmark'),
      where: $('train-where'),
      whereText: $('train-where-text'),
      memory: $('train-memory'),
      memoryText: $('train-memory-text'),
      memoryDetails: $('train-memory-details'),
    };
    this.memoryLine = null; // {id, label} of the line whose memory the end card shows
    this.el.memoryDetails.addEventListener('click', () => {
      if (this.memoryLine) showLineMemory(this.memoryLine.id, this.memoryLine.label);
    });
    this.el.where.addEventListener('click', () => {
      this.el.whereText.hidden = false;
      this.el.where.hidden = true;
    });
    this.el.bookmark.addEventListener('click', () => this.toggleBookmark());
    this.commentsRevealed = false;
    this.el.next.addEventListener('click', () => this.nextLine());
    this.el.retry.addEventListener('click', () => this.retryLine());
    this.el.continue.addEventListener('click', () => this.continueVsEngine());
    this.el.stop.addEventListener('click', () => this.stop());
    this.el.done.addEventListener('click', () => this.stop());
    this.el.commentsShow.addEventListener('click', () => {
      this.commentsRevealed = true; // a peek, not counted as a mistake
      this._applyComments();
    });
  }

  get active() {
    return this.session !== null;
  }

  /** Whether the user may move pieces right now. */
  canMove() {
    return this.active && !this.busy && !this.session.finished && !this.session.lineComplete() && this.session.isUserTurn();
  }

  // ---- session lifecycle ------------------------------------------------

  async start(opening, mode, lineId = null, tag = null, label = null) {
    let data;
    try {
      data = await api.training(opening.id, mode, lineId, tag?.id ?? null);
    } catch (err) {
      toast(err.message, 'error');
      return;
    }
    if (data.lines.length === 0) {
      const where = tag ? `${opening.name} › ${tag.name}` : opening.name;
      toast(mode === 'due' ? `Nothing due in ${where}.` : `${where} has no lines yet.`);
      return;
    }
    this.suspended = null;
    this.alerts = [];
    this.session = new TrainingSession(data);
    this.board.setOrientation(data.opening.color);
    this.el.title.textContent = `Training: ${data.opening.name}${label ? ` › ${label}` : tag && !lineId ? ` › ${tag.name}` : ''}`;
    this.el.box.hidden = false;
    this.el.summary.hidden = true;
    this.onModeChange(true);
    this.voice?.sessionStarted();
    this._beginLine();
    // On phones the Train button is below the board: bring the board back into view.
    const boardTop = document.querySelector('.board-area').getBoundingClientRect().top;
    if (boardTop < 0) window.scrollTo({ top: window.scrollY + boardTop - 8, behavior: 'smooth' });
  }

  stop() {
    clearTimeout(this.timer);
    this.checker.stop();
    this.busy = false;
    this.el.commentsNote.hidden = true;
    this.session = null;
    this.voice?.sessionEnded();
    this._setHint(null);
    this.el.box.hidden = true;
    this.onModeChange(false);
    this.render();
  }

  // ---- play on against the engine ---------------------------------------------
  // The line's result is already saved when its end card shows, so the game that
  // follows is practice only. The session is put aside, not ended, so the next line
  // follows the game.

  /** Ask the page to start a game from the final position of the finished line. */
  continueVsEngine() {
    const s = this.session;
    if (!s || !s.lineComplete()) return;
    this.onContinue({ side: s.color, opening: s.opening.name, last: s.index + 1 >= s.total });
  }

  /** Leave training mode but keep the session to come back to. The board keeps the line's moves. */
  suspend() {
    if (!this.session) return;
    clearTimeout(this.timer);
    this.suspended = this.session;
    this.session = null;
    this.voice?.sessionEnded();
    this._setHint(null);
    this.el.commentsNote.hidden = true;
    this.el.box.hidden = true;
    this.onModeChange(false);
  }

  /** Back from the game: carry on with the next line (or the session summary). */
  resume() {
    const s = this.suspended;
    if (!s) return;
    this.suspended = null;
    this.session = s;
    this.el.box.hidden = false;
    this.onModeChange(true);
    this.voice?.sessionStarted();
    this.nextLine();
  }

  /** The game ended without going back to training: drop the session. Returns the lines not reached. */
  discardSuspended() {
    const s = this.suspended;
    this.suspended = null;
    return s ? s.total - s.index - 1 : 0;
  }

  _beginLine() {
    clearTimeout(this.timer);
    const s = this.session;
    this.el.end.hidden = true;
    this.checks = [];
    this.el.progress.textContent = `Line ${s.index + 1} of ${s.total}${s.practice ? ' · practice' : s.retry ? ' · retry' : s.transposedFrom.has(s.line?.id) ? ' · again after a transposition' : ''}`;
    this._setHint(null);
    this.game.load(START_FEN);
    this._message('');
    this.commentsRevealed = false;
    this._applyComments();
    this._showBookmark();
    this.render();
    this.voice?.lineStarted(s);
    this._continue();
  }

  /** Play the opponent's replies until it's the user's turn or the line ends. */
  _continue() {
    const s = this.session;
    if (!s) return;
    if (s.lineComplete()) {
      this._finishLine();
      return;
    }
    if (s.isUserTurn()) {
      this._message(s.ply === 0 ? `You play ${s.color}. Your move.` : 'Your move.');
      this.render();
      this.voice?.yourTurn(s.ply === 0);
      return;
    }
    this._message('');
    this.timer = setTimeout(() => {
      if (this.session !== s) return; // stopped meanwhile
      const m = s.opponentMove();
      this.game.play(m.uci.slice(0, 2), m.uci.slice(2, 4), m.uci[4]);
      this.render();
      this.voice?.opponentMoved(m.san);
      this._continue();
    }, OPPONENT_DELAY_MS);
  }

  /** Called by the page when the user drops a piece (promotion already chosen). */
  async onUserMove(from, to, promotion) {
    const s = this.session;
    if (!this.canMove()) {
      this.render(); // not your turn: put the piece back
      return;
    }
    const uci = `${from}${to}${promotion ?? ''}`;
    const expected = s.expected();
    const fenBefore = this.game.fen();
    const next = uci !== expected.uci ? afterMove(fenBefore, uci) : null;
    let again = false; // transposing out of this line a second time
    if (next && (s.canTranspose() || s.transposedFrom.has(s.line.id))) {
      this.busy = true;
      let t = null;
      try {
        t = await api.transposition(s.opening.id, next.fen, s.line.id);
      } catch {
        t = null; // can't tell: treat it as a wrong move
      }
      this.busy = false;
      if (this.session !== s || s.expected() !== expected) return; // stopped or moved on meanwhile
      if (t && s.canTranspose()) {
        s.transpose(uci, next.san, t);
        this._setHint(null);
        this.game.play(from, to, promotion);
        this.render();
        this.voice?.refresh();
        this._continue();
        return;
      }
      again = Boolean(t);
    }
    const result = s.tryMove(uci);
    if (result.correct) {
      this._setHint(null);
      this.game.play(from, to, promotion);
      this.render();
      this.voice?.refresh();
      this._continue();
      return;
    }
    this.render(); // snap the piece back
    this._applyComments();
    if (again) {
      this._setHint(s.revealMove());
      this._message(`That transposes into another of your lines again. This line plays ${expected.san} here: play the move shown by the arrow.`, 'wrong');
      document.dispatchEvent(new CustomEvent('mpct:sound', { detail: 'wrong' }));
      this.voice?.wrong(s.hint(), expected.san);
      return;
    }
    this._setHint(result.hint);
    const tip =
      result.hint?.type === 'move'
        ? 'Play the move shown by the arrow.'
        : result.hint?.type === 'piece'
          ? 'Hint: move the highlighted piece.'
          : 'Try again.';
    this._message(`Not the repertoire move. ${tip}`, 'wrong');
    document.dispatchEvent(new CustomEvent('mpct:sound', { detail: 'wrong' }));
    this.voice?.wrong(result.hint, s.expected()?.san);
    this._checkMove(s, s.attempts.at(-1), fenBefore, uci, tip);
  }

  /** Ask the engine how good a wrong move was; say so if it was good, and keep the loss for the review. */
  _checkMove(s, attempt, fen, uci, tip) {
    const job = this.checker.check(fen, uci, s.color).then((j) => {
      if (!j || this.session !== s) return;
      s.setLoss(attempt, j.loss);
      const still = s.attempts.at(-1) === attempt && s.isUserTurn() && !s.lineComplete();
      if (still && isGood(j.loss)) {
        this._message(`Good move (within 5% of the best), but not your line. ${tip}`, 'wrong good-alt');
      }
    });
    this.checks.push(job);
  }

  /** A move said or typed in hands-free mode (already confirmed if it was a wrong one). */
  voiceMove(uci) {
    this.onUserMove(uci.slice(0, 2), uci.slice(2, 4), uci[4]);
  }

  /** "That was a mishearing": take back the last wrong try on this move. */
  undoMistake() {
    const s = this.session;
    if (!s?.undoMistake()) return false;
    this._setHint(s.hint());
    this._applyComments();
    this._message('Mistake taken back: it won’t count. Your move.');
    this.voice?.refresh();
    return true;
  }

  async _finishLine() {
    const s = this.session;
    const reviews = s.reviews();
    const tr = s.transposition;
    const mistakes = s.mistakes;
    const checks = this.checks;
    s.recordResult();
    this.render();
    this._message('');
    const lineSans = s.baseLine?.moves?.map((m) => m.san) ?? [];
    const headline = tr
      ? mistakes === 0
        ? '✓ You transposed into another of your lines and finished it correctly.'
        : `✗ You transposed into another of your lines and made ${plural(mistakes, 'mistake')} there.`
      : mistakes === 0
        ? '✓ Line complete, no mistakes.'
        : `✗ Line complete with ${plural(mistakes, 'mistake')}.`;
    if (mistakes === 0) setTimeout(() => document.dispatchEvent(new CustomEvent('mpct:sound', { detail: 'success' })), 250);

    // Show the result now; the stage and next review follow once the review is saved (which
    // waits briefly for engine verdicts on wrong moves, so their losses go with it).
    const seq = (this.finishSeq = (this.finishSeq ?? 0) + 1);
    this.el.result.textContent = headline;
    this.el.result.className = `train-result ${mistakes === 0 ? 'good' : 'bad'}`;
    this.el.memoryText.textContent = '';
    this.el.memory.hidden = true;
    if (tr) {
      const moveNo = Math.ceil(tr.ply / 2);
      const intoSans = tr.into.moves.map((m) => m.san);
      this.el.whereText.textContent =
        `Your ${moveNo}${tr.ply % 2 ? '.' : '...'}${tr.san} (this line plays ${tr.bookSan}) reached ${tr.intoOpening.name}: ${movetext(intoSans)}.`;
    }
    this.el.where.hidden = !tr;
    this.el.whereText.hidden = true;
    const last = s.index + 1 >= s.total;
    this.el.next.textContent = s.mustRetry ? 'Try this line again' : last ? 'Finish' : 'Next line';
    this.el.retry.hidden = s.mustRetry;
    this.el.continue.hidden = s.mustRetry;
    delete this.el.end.dataset.saved;
    this.el.end.hidden = false;
    this.el.next.focus();

    // Saves run one after another, so a quick retry is recorded after the miss it follows.
    this.saving = (this.saving ?? Promise.resolve()).then(() => this._saveReviews(s, reviews, checks, tr, mistakes, lineSans));
    const { resultText, memoryText, lineId } = await this.saving;
    if (this.session !== s || this.finishSeq !== seq) return; // stopped, or moved on to another line
    if (lineId != null) this.memoryLine = { id: lineId, label: movetext(lineSans) };
    this.el.result.textContent = headline + resultText;
    // Kept out of resultText, which hands-free mode reads aloud.
    this.el.memoryText.textContent = memoryText;
    this.el.memory.hidden = !memoryText;
    this.el.end.dataset.saved = '1'; // the stage and next review are in (tests wait for this)
    this.voice?.lineFinished(headline + resultText, last && !s.mustRetry);
  }

  /** Record a finished line's reviews; the text that follows the headline, and the memory line. */
  async _saveReviews(s, reviews, checks, tr, mistakes, lineSans) {
    let resultText = '';
    let memoryText = '';
    let lineId = null;
    if (checks.length) await Promise.race([Promise.all(checks), new Promise((r) => setTimeout(r, 4000))]);
    try {
      const saved = [];
      for (const rv of reviews) saved.push(await api.recordReview(rv.lineId, rv.practice, rv.attempts, rv));
      const last = saved.at(-1);
      if (tr) {
        resultText += mistakes ? ` That line is ${describeReviewDate(last.next_review_on)}.` : '';
        resultText += ' This one wasn’t counted: try it again.';
      } else {
        resultText += reviews[0].practice
          ? ' Practice run: the schedule is unchanged.'
          : last.early && last.correct
            ? ` Early review (not due yet): stays at stage ${last.streak}, ${describeReviewDate(last.next_review_on)}.`
            : ` Stage ${last.streak}, ${describeReviewDate(last.next_review_on)}.`;
        memoryText = memorySummary(last);
      }
      lineId = last.line_id;
      for (const a of saved.flatMap((x) => x.alerts ?? [])) {
        this.alerts.push(a);
        resultText += ` You’ve now played ${a.san} instead of ${a.book_san} ${a.count} times: it’s on the Dashboard under “Moves you keep playing instead”.`;
      }
    } catch (err) {
      resultText += ` (Not saved: ${err.message})`;
    }
    return { resultText, memoryText, lineId };
  }

  retryLine() {
    this.session.retryLine();
    this._beginLine();
  }

  nextLine() {
    const s = this.session;
    if (s.mustRetry) {
      this.retryLine(); // after a transposition the line has to be tried again
      return;
    }
    s.nextLine();
    if (s.finished) {
      this._showSummary();
    } else {
      this._beginLine();
    }
  }

  _showSummary() {
    const sum = this.session.summary();
    this.el.end.hidden = true;
    this.el.progress.textContent = 'Session complete';
    this._message('');
    this.el.summary.hidden = false;
    this._showBookmark();
    $('train-summary-text').textContent =
      `${plural(sum.reviewed, 'line')} reviewed: ${sum.correct} correct` +
      (sum.fixed ? ` (${sum.fixed} on a retry)` : '') +
      (sum.failed ? `, ${sum.failed} to repeat (due again today).` : '.') +
      (this.alerts.length
        ? ` New on the Dashboard under “Moves you keep playing instead”: ${this.alerts.map((a) => `${a.san} for ${a.book_san}`).join(', ')}.`
        : '');
    this.el.done.focus();
    this.voice?.summary($('train-summary-text').textContent);
  }

  // ---- bookmark -------------------------------------------------------------

  _showBookmark() {
    const line = this.session?.line;
    const b = this.el.bookmark;
    b.hidden = !line;
    if (!line) return;
    b.textContent = line.bookmarked ? '★' : '☆';
    b.setAttribute('aria-pressed', String(Boolean(line.bookmarked)));
    b.title = line.bookmarked ? 'Remove bookmark' : 'Bookmark this line';
    b.setAttribute('aria-label', b.title);
  }

  /** One tap, no dialog, so training isn't interrupted. Notes are edited on the Dashboard. */
  async toggleBookmark() {
    const line = this.session?.line;
    if (!line) return;
    try {
      if (line.bookmarked) {
        if (line.bookmark_note) {
          const ok = await confirmDialog('Remove this bookmark?', `Its note is deleted too:\n“${line.bookmark_note}”`, 'Remove');
          if (!ok) return;
        }
        await api.removeBookmark(line.id);
        Object.assign(line, { bookmarked: false, bookmark_note: null });
        toast('Bookmark removed');
      } else {
        await api.setBookmark(line.id);
        Object.assign(line, { bookmarked: true, bookmark_note: null });
        toast('Bookmarked. Add a note from the Dashboard.');
      }
    } catch (err) {
      toast(err.message, 'error');
    }
    if (this.session?.line === line) this._showBookmark();
  }

  // ---- display helpers ----------------------------------------------------

  /** Show or hide the comments for the current line, and say clearly when they're hidden. */
  _applyComments() {
    const state = this.session.commentState();
    const visible = state.show || this.commentsRevealed;
    this.panel.setCommentsVisible(visible);
    const note = this.el.commentsNote;
    note.classList.toggle('after-mistake', state.reason === 'mistake');
    if (!state.show && !this.commentsRevealed) {
      this.el.commentsNoteText.textContent = `Comments hidden: this line is at stage ${state.streak}.`;
      this.el.commentsShow.hidden = false;
      note.hidden = false;
    } else if (state.reason === 'mistake' && this.session.line?.streak >= 2) {
      this.el.commentsNoteText.textContent = 'Comments shown again after a mistake on this line.';
      this.el.commentsShow.hidden = true;
      note.hidden = false;
    } else {
      note.hidden = true;
    }
  }

  _message(text, kind = '') {
    this.el.message.textContent = text;
    this.el.message.className = `train-message ${kind}`;
  }

  _setHint(hint) {
    this.hintShapes = !hint
      ? []
      : hint.type === 'piece'
        ? [{ orig: hint.from, brush: 'yellow' }]
        : [{ orig: hint.from, dest: hint.to, brush: 'red' }];
    this.board.setLayer('hint', this.hintShapes);
  }
}
