// Training session: walks through lines move by move. Pure logic, no DOM, so it can
// be unit tested in Node. The page plays the opponent's moves and the user's correct
// moves on the board; this class decides what's expected, counts mistakes, gives
// hints and builds the review sent to the server when a line is finished.
//
//   1 wrong move on a ply  -> just try again
//   2 wrong                -> hint: highlight the piece to move
//   3 or more wrong        -> hint: show the whole move
//
// Any mistake makes the line count as failed. Retrying a failed line is a real
// review: get it right and it counts as correct. Retrying a line you got right
// is practice: recorded, but it doesn't change the schedule. The server also leaves the
// schedule alone for a clean run of a line that wasn't due yet (an early review).
//
// Transpositions: a move that isn't the line's but reaches a position in another of your
// lines (B) isn't a mistake. The session carries on in B from there (transpose()). Line A's
// attempt is neutral and A must be tried again (mustRetry); B's part is a partial review
// (its mistakes count against B only). Transposing out of A again on that retry is a miss.

export const HINT_PIECE_AFTER = 2;
export const HINT_MOVE_AFTER = 3;
// Comments stay visible while a line is still being learned (as in the desktop app).
export const SHOW_COMMENTS_BELOW_STREAK = 2;

export class TrainingSession {
  /**
   * @param {{ opening: {id, name, color}, lines: {id, streak, next_review_on, moves: {ply, uci, san}[]}[] }} data
   */
  constructor(data) {
    this.opening = data.opening;
    this.color = data.opening.color;
    this.lines = data.lines;
    this.index = 0; // which line
    this.results = []; // { lineId, correct, mistakes, retried } latest real (non-practice) result per line
    this.failedLines = new Set(); // lines with a mistake this session: keep their comments visible
    this.transposedFrom = new Set(); // lines left by a transposition this session: no second time
    this.startLine(false);
  }

  get total() {
    return this.lines.length;
  }

  /** The line being played: the session's line, or the one transposed into. */
  get line() {
    return this.transposition?.into ?? this.lines[this.index] ?? null;
  }

  /** The session's own line (line A while playing on in a line transposed into). */
  get baseLine() {
    return this.lines[this.index] ?? null;
  }

  get finished() {
    return this.index >= this.lines.length;
  }

  startLine(practice, retry = false) {
    this.practice = practice;
    this.retry = retry; // a real review of a line failed just before
    this.ply = 0; // moves played so far in this line
    this.attempts = []; // { ply, uci, loss? } for every user move tried (loss filled in by setLoss)
    this.transposition = null; // { from: line A, fromAttempts, into: line B, intoOpening, fromPly, uci, san, ply, bookSan }
    this.mustRetry = false;
    this.wrongHere = 0; // wrong tries on the current move
    this.mistakes = 0;
    this.failedBefore = this.failedLines.has(this.line?.id); // a mistake on this line earlier in the session
  }

  /** The move the line expects next, or null when the line is complete. */
  expected() {
    return this.line?.moves[this.ply] ?? null;
  }

  lineComplete() {
    return !this.finished && this.ply >= this.line.moves.length;
  }

  isUserTurn() {
    const m = this.expected();
    return Boolean(m) && (m.ply % 2 === 1) === (this.color === 'white');
  }

  /**
   * Whether comments are shown for the current line, and why:
   *   'learning' (streak below SHOW_COMMENTS_BELOW_STREAK), 'mistake' (a mistake on this line
   *   this session), or 'known' (hidden: the line has been played correctly often enough).
   */
  commentState() {
    if (this.mistakes > 0 || this.failedLines.has(this.line?.id)) return { show: true, reason: 'mistake' };
    const streak = this.line?.streak ?? 0;
    if (streak < SHOW_COMMENTS_BELOW_STREAK) return { show: true, reason: 'learning', streak };
    return { show: false, reason: 'known', streak };
  }

  showComments() {
    return this.commentState().show;
  }

  /** Advance past the opponent's move; returns it so the page can play it. */
  opponentMove() {
    if (this.isUserTurn()) throw new Error('It is the user’s turn');
    const m = this.expected();
    this.ply += 1;
    this.wrongHere = 0;
    return m;
  }

  /**
   * The user tried a move (UCI, including promotion letter).
   * @returns {{ correct: boolean, move?: object, hint: null | {type: 'piece', from} | {type: 'move', from, to} }}
   */
  tryMove(uci) {
    const m = this.expected();
    if (!m || !this.isUserTurn()) throw new Error('Not the user’s turn');
    this.attempts.push({ ply: m.ply, uci });
    if (uci === m.uci) {
      this.ply += 1;
      this.wrongHere = 0;
      return { correct: true, move: m, hint: null };
    }
    this.wrongHere += 1;
    this.mistakes += 1;
    this.failedLines.add(this.line.id);
    return { correct: false, hint: this.hint() };
  }

  /**
   * Whether a move that isn't the line's may be a transposition: the first try on this move,
   * no mistakes yet in the line, not practice, and the line hasn't been left that way already
   * this session.
   */
  canTranspose() {
    return !this.practice && !this.transposition && this.mistakes === 0 && this.wrongHere === 0 && !this.transposedFrom.has(this.line?.id);
  }

  /**
   * The user's move `uci` (SAN `san`) reached a position in another line (`t`: {opening, line,
   * from_ply} from GET /openings/{id}/transposition). Carry on in that line.
   */
  transpose(uci, san, t) {
    const m = this.expected();
    if (!m || !this.isUserTurn() || !this.canTranspose()) throw new Error('Can’t transpose now');
    const from = this.line;
    this.transposition = {
      from,
      fromAttempts: [...this.attempts, { ply: m.ply, uci }],
      into: t.line,
      intoOpening: t.opening,
      fromPly: t.from_ply,
      uci,
      san,
      ply: m.ply,
      bookSan: m.san,
    };
    this.transposedFrom.add(from.id);
    this.ply = t.line.moves.findIndex((x) => x.ply === t.from_ply);
    if (this.ply < 0) this.ply = t.line.moves.length;
    this.attempts = [];
    this.wrongHere = 0;
    this.mistakes = 0;
  }

  /** Engine's verdict on a try: win% it gave away against the best. */
  setLoss(attempt, loss) {
    if (this.attempts.includes(attempt) || this.transposition?.fromAttempts.includes(attempt)) attempt.loss = loss;
  }

  /** Show the move straight away (e.g. after transposing out of the line a second time). */
  revealMove() {
    this.wrongHere = Math.max(this.wrongHere, HINT_MOVE_AFTER);
    return this.hint();
  }

  /** Whether the last try was a wrong move on the move still to play (so it can be taken back). */
  canUndoMistake() {
    const m = this.expected();
    const last = this.attempts.at(-1);
    return Boolean(m && last && last.ply === m.ply && last.uci !== m.uci && this.wrongHere > 0);
  }

  /**
   * Take back the last wrong try ("that was a mishearing" in hands-free mode): it no longer
   * counts as a mistake, isn't sent with the review and doesn't earn a hint.
   */
  undoMistake() {
    if (!this.canUndoMistake()) return false;
    this.attempts.pop();
    this.wrongHere -= 1;
    this.mistakes -= 1;
    if (this.mistakes === 0 && !this.failedBefore) this.failedLines.delete(this.line.id);
    return true;
  }

  /** The hint earned so far on the current move. */
  hint() {
    const m = this.expected();
    if (!m || !this.isUserTurn()) return null;
    const from = m.uci.slice(0, 2);
    if (this.wrongHere >= HINT_MOVE_AFTER) return { type: 'move', from, to: m.uci.slice(2, 4) };
    if (this.wrongHere >= HINT_PIECE_AFTER) return { type: 'piece', from };
    return null;
  }

  /** What to POST to /api/lines/{id}/reviews once the line is complete. */
  review() {
    return { lineId: this.line.id, practice: this.practice, attempts: this.attempts };
  }

  /**
   * Every review to POST once the line is complete: one normally; after a transposition, line A
   * (neutral) and line B's part.
   */
  reviews() {
    const t = this.transposition;
    if (!t) return [this.review()];
    return [
      { lineId: t.from.id, practice: false, attempts: t.fromAttempts, transposed: true },
      { lineId: t.into.id, practice: false, attempts: this.attempts, fromPly: t.fromPly },
    ];
  }

  /** Record the outcome of the line just finished. A retry replaces the failed result. */
  recordResult() {
    const t = this.transposition;
    if (t) {
      // Line A wasn't failed: try it again. Line B's mistakes count against B.
      this.mustRetry = true;
      this.lastCorrect = undefined;
      if (this.mistakes > 0) {
        const result = { lineId: t.into.id, correct: false, mistakes: this.mistakes, retried: false, transposed: true };
        const i = this.results.findIndex((r) => r.lineId === result.lineId);
        if (i >= 0) this.results[i] = result;
        else this.results.push(result);
      }
      return;
    }
    this.lastCorrect = this.mistakes === 0;
    if (this.practice) return;
    const result = { lineId: this.line.id, correct: this.lastCorrect, mistakes: this.mistakes, retried: this.retry };
    const i = this.results.findIndex((r) => r.lineId === result.lineId);
    if (i >= 0) this.results[i] = result;
    else this.results.push(result);
  }

  /** Play the line again: a real review after a failure or a transposition, practice after a clean run. */
  retryLine() {
    if (this.mustRetry) {
      this.startLine(false, false);
      return;
    }
    const failed = this.lastCorrect === false;
    this.startLine(!failed, failed);
  }

  nextLine() {
    this.lastCorrect = undefined;
    this.index += 1;
    this.startLine(false);
  }

  summary() {
    const correct = this.results.filter((r) => r.correct).length;
    const fixed = this.results.filter((r) => r.correct && r.retried).length;
    return { reviewed: this.results.length, correct, fixed, failed: this.results.length - correct, total: this.total };
  }
}
