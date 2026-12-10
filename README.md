# MPCT — Multi Purpose Chess Tool (web)

Web rebuild of the PyQt MPCT desktop app: opening repertoire builder, spaced-repetition
opening trainer, engine analysis and games database, usable from any device.

- **Backend:** FastAPI (Python). Serves the JSON API under `/api` and the static frontend.
- **Frontend:** plain ES modules, no build step. [chessground](https://github.com/lichess-org/chessground)
  draws the board, [chess.js](https://github.com/jhlywa/chess.js) enforces the rules.
- **Engine (later):** Stockfish compiled to WebAssembly, running in the browser.
- **Database (from Phase 2):** PostgreSQL.
- **Hosting:** Docker Compose on the home server, behind a Cloudflare tunnel + Cloudflare Access.

The full plan, decisions and data model are in the project's
[Architecture & Migration Plan](https://claude.ai/artifact/ToeRp5xeTfkE3tBMef25sV).

## Status

| Phase | Scope | State |
| --- | --- | --- |
| 0 | FastAPI skeleton, Docker, health check | Done |
| 1 | Board: legal moves, move list, navigation, promotion, flip, FEN | Done |
| 2 | Postgres + repertoire API | Done |
| 3 | Repertoire UI: pickers, explorer, add/delete line, comments | Done |
| 4 | Opening trainer: spaced repetition, hints, practice retries | Done |
| 5 | Review dashboard | Done |
| 6 | Legacy data import (openings, lines, comments) | Done |
| 7 | Engine analysis (Stockfish 19 Lite in the browser) | Done |
| 7b | Play against the engine | Done |
| 8 | Games database: save, edit, PGN import/export, compare with repertoire | Done |
| — | Bookmarked lines; engine review of the moves on the board | Done |
| — | Paused lines; repertoire checks (one move per position) | Done |
| — | Repertoire in the wild: watched positions in tournament games | Done |
| — | Puzzles: the Lichess puzzle database, your own puzzle rating | Done |
| — | Puzzles from your own games, with spaced repetition | Done |
| — | Play on against the engine from the end of a training line | Done |
| — | Position drill: random repertoire positions without the moves before them | Done |
| — | Repertoire gap finder: masters replies your repertoire doesn't cover | Done |
| — | Masters explorer on the board: masters moves and top games for any position | Done |
| — | Hands-free training: moves read aloud, say yours | Done |
| — | Lichess game import: your recent Lichess games into Games, onto the board | Done |
| — | Game groups (OTB / Online / Practice / Other) and the Your games explorer on the board | Done |
| — | Import a Chessable course export as an opening (lines, notes, chapter tags) | Done |
| — | Training tab: tactics, strategy and endgame courses worked through move by move | Done |
| — | Training tab grouped by kind; Woodpecker Method cycles with timed puzzles | Done |
| — | Puzzles moved into the Training tab | Done |
| — | Endgame drills: random mates and K+P v K against perfect (tablebase) defence | Done |
| — | Training tab redesign: a hub where puzzles, courses and drills each have their own look | Done |
| — | Named endgames: Lucena, Philidor, Vančura, Q v P, Q v R, R v B, wrong rook pawn, Réti (win and defend drills with guides) | Done |
| — | Stats tab: time spent on openings, tactics, endgames, strategy, games and analysis | Done |
| — | Endgame studies: your own database of composed studies from PGN files, by kind of ending, with favourites | Done |
| — | Practical tab: moves in your openings that take the opponent into sharp, only-move territory, even at an engine cost; engine-only measures (backlog item 7) | Done |
| — | Practical tab: check my moves — flag repertoire moves that give away more than a chosen win% against the engine's best | Done |
| — | Pass a move on the analysis board, to see what the other side would play (analysis only) | Done |
| — | Dashboard: early reviews don't move the schedule; streak rows list their lines; progress by branch and for the whole repertoire | Done |
| — | Spaced repetition: a mistake drops a line two stages instead of resetting it; Stats tab recall by stage | Done |
| — | Training: good-move-but-not-your-line message, transpositions into your other lines, moves you keep playing instead | Done |
| — | Deviation drill: the app plays your lines and sometimes leaves your repertoire; Dashboard › Deviations | Done |
| — | FSRS scheduling for lines (target recall, longest wait, fit to your history); recall card: predicted vs actual | Done |
| — | Line memory: FSRS numbers on the end-of-line card, per-line memory dialog, sort by lowest recall now | Done |
| — | Scheduler setting: fixed waits (default, mistake drops one stage) or FSRS; FSRS tracked in the background | Done |

## Using the board

- Move by dragging, or tap a piece then a square. Only legal moves are accepted; dots show where the selected piece can go.
- Promotions open a piece picker (Escape or tap outside to cancel).
- Navigate with the buttons, the move list, or keys: **←/→** step, **↑** end, **↓** start, **Home/End**, **F** flips.
  The mouse wheel over the board also steps through moves.
- Stepping back and playing a different move replaces the moves after it; replaying the same move keeps them.
- **Pass move** (with New board / Flip board under the board) skips the side to move, so the other side moves again: turn the engine on to see
  what they'd play here, i.e. what they're threatening. The pass shows as **--** in the move list and you can play on
  after it. It can't happen in a real game, so while the moves up to the board position include a pass nothing can be
  saved from them: no Add line, branch tag, position note, engine review, saving to Games, or playing the engine from
  there (the status line says *after a pass: analysis only*). Step back to before the pass and saving works again.
  Not allowed in check, and not while training, solving or playing the engine.
- Paste a FEN and press **Load FEN** (or Enter) to set up a position; **Copy FEN** copies the current one.
- Right-click drag draws arrows; right-click a square draws a circle.
- The current game is kept in the browser, so reloading the page (or a phone dropping the tab) doesn't lose it.
- **Move sounds**: a click for a move, a knock for a capture, a ping for check, two clicks for castling, a rising pair
  for promotion; a buzz for a wrong answer in training or puzzles and a chime for a clean line or a solved puzzle.
  Stepping forward plays the move's sound; going back and jumping are silent. **Sound on/off** (or **M**) under the
  board, remembered per device. Made in the browser with the Web Audio API (no sound files); phones start the sound
  on your first tap.

## Building a repertoire

- Pick a repertoire and opening at the top of the repertoire panel (**+** creates one; **Manage** renames or
  deletes). Choosing an opening turns the board to your side.
- **Repertoire moves** lists the opening's moves from the current position with how many lines use each, and
  draws them as green arrows. Tap one to play it. Below them, marked *transposes* with blue arrows: other moves that
  reach a position somewhere in the opening's lines by another move order (e.g. with 1.d4 d5 2.c4 e6 3.Nf3 in your
  lines, after 1.d4 d5 2.Nf3 e6 it lists c4), with how many lines pass through that position. This works from
  positions that aren't in your lines too.
- **Add line** saves the moves up to the current position. It reports whether that created a new line, extended
  an existing one, or was already covered.
- **Pause line** pauses every line in the opening that passes through the current position (see Paused lines
  below); in a position whose lines are all paused it reads **Resume line**.
- **Delete line** deletes every line in the opening that passes through the current position, after confirming
  how many.
- **Comment** notes are saved automatically as you type, per repertoire. The previous position's comment is
  shown underneath.

## API

Interactive docs: `/api/docs` (Swagger UI). Positions are sent as FEN; move counters and an
en passant square that allows no capture are ignored, so transpositions match.

| Method + path | Purpose |
| --- | --- |
| `GET/POST /api/repertoires` | List / create repertoires |
| `PATCH/DELETE /api/repertoires/{id}` | Rename / delete (cascades to everything in it) |
| `GET/POST /api/repertoires/{id}/openings` | List (with line, due and next-review counts) / create openings |
| `GET/PATCH/DELETE /api/openings/{id}` | One opening: summary / rename or recolour / delete |
| `POST /api/openings/{id}/copy` | Copy into a repertoire `{"repertoire_id": 2, "name": null}` (blank name keeps it): lines, schedule, review history, bookmarks, branch tags, drill attempts, and position comments the target lacks; the original stays. Returns the new opening plus `tags`/`comments` copied |
| `GET /api/openings/{id}/lines` | Lines with their moves (SAN + UCI) |
| `POST /api/openings/{id}/lines` | Save moves `{"moves": ["e2e4", ...]}`: `created`, `extended` or `exists` |
| `GET/DELETE /api/openings/{id}/lines/through?fen=` | Count / delete the lines passing through a position |
| `DELETE /api/lines/{id}` | Delete one line |
| `POST /api/openings/{id}/lines/through/pause?fen=` | Pause the live lines through a position |
| `POST /api/openings/{id}/lines/through/resume?fen=` | Resume the paused lines through a position `{"swap": false, "force": false}` |
| `POST /api/lines/pause`, `POST /api/lines/resume` | Same by id: `{"line_ids": [...]}` (resume also takes `swap`/`force`) |
| `GET /api/openings/{id}/paused` | The opening's paused branches (lines paused together, with the moves they share) |
| `GET /api/repertoires/{id}/conflicts` | Repertoire checks: positions where your live lines give more than one move |
| `POST /api/repertoires/{id}/conflicts/keep` | Keep one move there `{"color", "position_id", "uci"}`: pauses the live lines with the others |
| `PUT/DELETE /api/lines/{id}/bookmark` | Bookmark a line (optional note) / remove the bookmark |
| `GET /api/openings/{id}/explorer?fen=` | Repertoire moves from a position, with line counts, then moves that transpose into the lines (`transposes`, blue), then moves leading into a position of another opening of the same repertoire and colour, by transposition or where the openings split (`opening: {id, name}`, orchid); on their move, last, their other moves after which you have a move back into the lines or another opening (`reply: {uci, san}`, faint dashed rows and arrows). Each row's `tag` names the branch tag on the position it leads to |
| `GET/PUT /api/repertoires/{id}/comment` | Read / save a position comment (empty comment deletes it) |

Lines always start from the initial position. Extending a line makes it due for review today,
since it now has moves you haven't trained.

## Engine analysis

Stockfish 19 Lite runs in the browser (a Web Worker), so the server does no work. The multi-threaded build is
used because the app is cross-origin isolated (falls back to single-threaded otherwise); phones use at most 2
threads and a smaller hash.

- **Engine on/off** in the engine panel (setting remembered). Shows the evaluation (from White's side, `#3` = mate
  in 3), depth, and the best 1–5 lines; **Lines** and **Depth** (12–30 or no limit) are adjustable.
- Click any move in a line to play the line up to that move.
- Engine arrows are coloured by how much winning chance (win%, as on the Practical tab) each line gives away
  against the best: purple = best (thick), slightly paler purple = within 2%, lavender = within 7% (a good move),
  orange = within 15%, red = worse (thin). Green and blue stay for repertoire moves and transpositions. **Arrows** setting: all lines / good moves only / best only.
  Until depth 12 only the best move gets an arrow (shallow evals jump about). An evaluation bar sits beside the
  board and flips with it.
- Analysis pauses during training (and is hidden), on the dashboard, and while the tab is in the background.

## Engine review

**Review** (engine panel, next to Play vs engine) analyses every position from the start up to the position on the
board: an opened game, a repertoire line opened with Show, or moves you just played. Step back first to review only
part of a game.

- **Before it starts** a dialog says how many positions it will analyse and lets you pick the thinking time per
  position: Quick 0.3 s, Standard 1 s (default), Deep 3 s, each with an estimate. Positions analysed before are
  reused, so a second review (or one sharing an opening with an earlier one) is faster.
- **While it runs**: a progress bar with "Analysing position 23 of 81 · about 40 s left", the graph and marks filling
  in as each position finishes, and Cancel (what's done is kept; Review again continues). Stockfish runs in this
  browser on its own worker; the live engine pauses meanwhile. Keep the tab open; on phones the screen stays on.
- **Results**: an evaluation graph of White's winning chances (tap to jump to a move; a copper strip marks moves in
  the selected opening's repertoire), marks in the move list, and for the selected move: the verdict, notes (missed
  mate, allows mate, lets a winning position slip), the engine's best move and its evaluation (with a green arrow
  for flagged moves), White's winning chances in the position and the evaluation. A summary gives each side's
  accuracy and counts.
- **Review again** (in the review panel) re-analyses the same moves, wherever you are in them, suggesting the next
  longer thinking time. Positions already analysed at least that long are kept; the current results stay on screen
  until the better ones arrive, and the longer analysis replaces the shorter one on the server.
- **How moves are judged**, the same for both sides, by the drop in the mover's winning chances (Lichess's curve):
  4.5+ points `?!` inaccuracy (about half a pawn from a level position; Lichess uses 10), 20+ `?` mistake,
  30+ `??` blunder. `!` = only move: the engine's best move, at least
  20 points better than the second best. Accuracy per move uses Lichess's formula. Each side's game accuracy is
  Lichess's too: the mean of (a) the move accuracies weighted by how much the winning chances swung around each move
  and (b) their harmonic mean. A plain average (used before v0.21.0) let a long game of easy moves hide a game-losing
  blunder and gave 95%+ to players who lost badly.
- The review stays while you look through the moves and survives a reload; playing a different move closes it.
- **Reviewed games:** when a review of a saved game's whole game finishes (open it from Games, go to the end, then
  Review), the game is marked reviewed: its accuracy shows in the Games list and the game panel, and its mistakes
  become puzzles (see Puzzles › From your games). A review that stops at an earlier move doesn't count. Editing the
  moves makes the game unreviewed again ("Moves changed: save the game, then review it"). **Review N unreviewed
  games** in the Games tab reviews them all one after another (1 s per position, reusing saved analysis), with
  progress and Stop (finished games are kept).
- **Saved evaluation**: whenever the board shows a position any review has analysed before (in any game or line,
  however it was reached), the engine panel shows White's winning chances and the score, even with the review
  closed. Hidden while the review panel is open or the live engine is on (they show the evaluation themselves), in
  training and in play.

Every analysed position is saved on the server (`position_evals`, keyed like repertoire positions, so transpositions
share it); a longer analysis replaces a shorter one, never the reverse. API: `POST /api/evals/lookup`
`{"fens": [...], "min_movetime_ms": 1000}` → evals in the same order (or null), `POST /api/evals`
`{"evals": [{"fen", "movetime_ms", "depth", "engine", "lines": [{"uci", "score": {"cp"|"mate"}, "pv"}]}]}`.

## Play against the engine

**Play vs engine** (in the engine panel) starts a game against Stockfish on the main board. Choose your side
(White, Black or random), a strength, and whether to start from the initial position or the position on the board
(handy for playing out a repertoire line). Your name is only used when saving.

Strengths: **Beginner ~800**, **Novice ~1000**, **Casual ~1200** use Stockfish's Skill Level with a shallow search
(ratings are rough); **1400–2500** use its built-in Elo limiter (UCI_LimitStrength); **Full strength** is unlimited.
The engine thinks for 0.1–1.5 s a move and never replies in under half a second.

While playing the engine panel and eval bar are hidden, and New board / Load FEN are unavailable. You can step back
through the moves to look, but only move at the end. **Take back** removes your last move and the engine's reply;
**Resign** and **Stop** (abandon, keeping the moves) ask first, as does starting training or opening a saved game.
A game in progress survives a reload. When it ends: **Save to games** (stored as "Practice vs engine" and opened
in the game panel), **Play again**, or **Analyse** (back to the normal board with the engine available).

Play uses its own Stockfish worker, so analysis settings are untouched. Nothing runs on the server.

## Branch tags

A tag names a position within one opening, e.g. "Queen's Gambit Accepted" after 1.d4 d5 2.c4 dxc4. Every line in
that opening passing through the position carries the tag (including transpositions and lines added later), and
tags can nest (a line can be in "QGA" and "QGA 3.e4").

- **Board:** the **Branches** section shows the tags along the current moves; tap one to jump there. **Tag this
  position** names the current position (not the start, and only where a line in the opening goes);
  **Rename tag** / **Remove tag** appear at a tagged position. Removing a tag keeps the lines.
- **Transpositions:** a branch shows from any position after its own, however you got there. If the moves played
  skipped the branch's position (another move order), its chip is blue; tap it to set up the branch's own moves.
  (`GET /api/openings/{id}/tags/at?fen=` lists the branches a position is in.)
- **Sub-branches:** a branch whose position comes later on another branch's main line (its shortest route passes
  through it) is nested under it in the **Lines** dropdowns (e.g. Semi-Slav under Slav). A branch with sub-branches
  also offers **Other … lines**: its lines in none of its sub-branches, to train or see on the dashboard on their own.
- **Training:** the **Lines** dropdown (shown once an opening has tags) limits Train due / Train all to one branch.
  Picking a branch there also moves the board to its position: a jump if the board's moves already pass through it
  (later moves are kept), otherwise the branch's moves are set up from the start (asking first if that would end a
  game against the engine or discard changes to an open game). "All lines" leaves the board alone.
- **Dashboard:** the same filter (stats then cover just that branch), and each line lists its tags.

API: `GET/POST /api/openings/{id}/tags` (`{"name", "fen"}`), `PATCH/DELETE /api/tags/{id}`; `tag_id=` on
`/api/openings/{id}/training` and `/api/openings/{id}/dashboard`.

## Training

- **Train due (n)** reviews the opening's lines that are due, most overdue first; **Train all** drills every line.
- The app plays the opponent's moves; you play yours. The explorer is hidden and navigation is locked so nothing
  gives the answer away.
- Comments show while a line is still being learned (stage under 2). From stage 2 they're hidden, and the
  training panel says so ("Comments hidden: this line is at stage 3") with a **Show comments** button to peek (not counted as a mistake). After a mistake
  they come back, and stay visible for that line for the rest of the session, including retries.
- Wrong move: it snaps back. After 2 wrong tries on a move the piece to move is highlighted; after 3 the move is
  shown as an arrow.
- **Scheduler** (Stats › Opening recall › Scheduling › Next reviews): **fixed waits** (the default) or **FSRS**.
  - **Fixed waits** (`app/core/scheduling.py`): each line has a **stage** 0–6 (`lines.stage`) with a wait of
    0, 1, 3, 7, 14, 30 or 60 days. A clean review when due moves it up a stage; a mistake drops it **one** stage and
    it's due again today. Put right while relearning, it keeps the dropped stage (at least 1) and waits that long;
    another mistake doesn't drop it further.
  - **FSRS** (Free Spaced Repetition Scheduler, `fsrs-rs-python`; `app/core/srs.py`): each line has a memory state,
    **stability** (days until the chance of playing it perfectly falls to 90%) and **difficulty**. A review is rated
    **Good** (clean) or **Again** (any mistake; Hard isn't used). The line is due when its predicted chance falls to
    your **target** (default 90%), capped at the **longest wait** (default 60 days). After a mistake it's due again
    today. The stage is a label from stability (largest wait above no longer than it).
  - FSRS tracks every line's memory **whichever scheduler is on**, so predicted recall (end-of-line card, line
    memory, recall card ticks, Dashboard) is always there. Switching to FSRS works every line's next review and
    stage out again; switching to fixed waits keeps the dates and each line moves on from its stage at its next
    review. Migration a7c9e1f3b5d8 added `lines.stage` (from stability) and switched to fixed waits without
    moving any dates.
- Clean early reviews (not due yet), clean partial reviews, practice runs and transpositions don't change the
  memory or the schedule; mistakes in early and partial reviews count.
- **Stages** 0–6 are labels for the screens that use them (comments hidden from stage 2, Mastered from 5, Progress
  rows): the largest old ladder wait (0, 1, 3, 7, 14, 30, 60 days) no longer than the line's stability, so stage 4
  means it should stay remembered 2–4 weeks. The API and database still call it `streak`.
- Each counted review stores its rating, FSRS's predicted chance beforehand (`line_reviews.recall`) and the memory
  after. Migration f6b8d0e2a4c7 worked these out from the history with FSRS's defaults, which also reset every
  reviewed line's next review date. Puzzles from your games and missed deviations still use the old stage ladder
  (`app/core/scheduling.py`).
- **Line memory**: the end-of-line card adds the predicted recall on the next review date (e.g. "Predicted recall
  at the next review: 78%."), with a reason when the memory barely moved (same-day review or not close to
  forgetting); after a mistake it says the line is due again today. **Details** there, or the stage cell on Dashboard › Lines (which
  also shows predicted recall today), opens a dialog: stage, recall now, stability, difficulty, last counted review,
  next review, why it's due then (target, under a day → tomorrow, capped at the longest wait, default parameters) and
  the review history with each review's predicted recall going in and stability after (`GET /api/lines/{id}/memory`).
  Lines can be sorted by **Lowest recall now**. The review response also carries `stability_before`, `difficulty`,
  `days_since` and `counted`; dashboard lines carry `stability` and `recall`.
- Stats › Opening recall › **Scheduling**: next reviews (fixed waits / FSRS); with FSRS, target (80/85/90/95%) and
  longest wait (1–12 months); **Fit to my history** (fits FSRS's 21 parameters to your counted reviews; with FSRS it
  then works out every line's next review again, with fixed waits it only updates predictions) and **Back to
  defaults**. Settings live in `app_settings` key `srs`; `GET|PATCH /api/srs`, `POST /api/srs/refit`, `/reset`.
- **Retry** after a failed line is that relearning review: get it right and it counts as correct and gets a
  short wait (fixed waits: its stage's wait, at least a day; FSRS: usually tomorrow); a mistake keeps it due today. The session summary counts the line as correct. Retrying a line you got right
  is practice: recorded, but doesn't change the schedule. Stopping half-way records nothing.
- Every move tried is stored (`move_attempts`), including the wrong move actually played.
- **Good move, but not your line**: after a wrong move the engine (in the browser) checks it. If it gives away less
  than 5 win% against the best, the message says so. It still counts as a mistake (the schedule records what you
  remembered) and counts towards hints as usual. The loss is stored with the try (`move_attempts.loss`).
- **Transpositions**: a move that isn't the line's but reaches a position in another of your lines (same repertoire
  and colour, opponent to move) isn't a mistake: training quietly carries on in that line. Finish it and the end card
  says you transposed, with **Show where** (the move and the line) hidden until tapped. The line you started isn't
  counted (`kind = 'transposed'`) and has to be tried again (**Try this line again**). Mistakes in the line you
  transposed into count against that line only (a partial review: down a stage, due today; a clean one changes
  nothing). Transposing out of the same line again on the retry is a miss, and the move is shown.
- **Moves you keep playing instead**: the same move instead of your repertoire's in a position, 3 or more times, each
  within 5% of the best, is listed on Dashboard › Deviations with **Make this my move** (adds it as a line and shows
  it on the board; your old branch is paused, so you can resume it later) and **Keep mine** (hidden until 3 more). The end card
  and the session summary say when one first gets there.
- **Play on vs engine** (on the end-of-line card) carries on from the line's final position against Stockfish, with
  you on the repertoire's side, to practise the middlegame plans. It asks only for a strength (the last one used is
  preselected). The line's result is already saved by then, so the game is practice and never changes the schedule.
  The training session waits: **Next line** (or **Finish training** after the last line) in the play panel goes back
  to it (asking first if the game is still on), and **Save to games** saves the game as
  "Practice vs engine (<opening>)" and goes back too. **Stop** / **Analyse** ends the game and the session (a
  message says how many lines were left); so does anything else that ends the game, such as starting other
  training. A reload keeps the game but not the waiting session.

### Hands-free training

While training, **🎧 Hands-free** (under the training title) reads the opponent's moves aloud and listens for
yours, so you can train away from the screen. It stays on for later sessions until you switch it off (per device),
and keeps the screen awake while on. Sessions count as real reviews, with the same rules as on the board.

- Say moves the way you'd read them: “knight F3”, “E4”, “E takes D5”, “bishop takes C6”, “castles kingside”,
  “E8 queen”. Piece names and letters the recogniser often mishears (“night”, “be”, “see”, “for”…) are understood.
  What was heard is matched against the legal moves only, and a square on its own means the pawn move.
- **A mishearing never fails a line**: the recogniser's guesses are all checked and any that is the expected move
  counts; a different legal move is read back (“I heard knight D3. Is that right?”) and only counts as a mistake
  after “yes”; nothing recognisable gets “say that again”. **That was a mishearing** (button or said) takes the
  last mistake on the current move back.
- Hints are spoken (“move your knight on G8”, then the move itself); the line's result is read out and the next
  line starts by itself.
- Commands: “repeat” (the last move again), “moves” (the line so far), “that was a mishearing”, “stop” (hands-free
  off; training carries on).
- **Type a move** in the box instead (SAN or the spoken form); typed wrong moves count without asking.
  **Hide pieces** trains blindfold (the board keeps its squares and last-move highlight).

Speech out uses the browser's voices. For listening there are two recognisers:

- **The browser's speech service** (Chrome, Edge, Samsung Internet, Safari): used by default where it exists, e.g.
  Chrome on Android. Gives several guesses per move; needs a connection (it's Google's/Apple's service).
- **Offline, in this browser**: [Vosk](https://alphacephei.com/vosk/) compiled to WebAssembly (Lichess's fork of
  vosk-browser, `web/vendor/vosk/`), listening only for chess words, so it's accurate for moves. Used automatically
  where there's no built-in recogniser (**Firefox**), and selectable under **Recognition** where both work. The
  model (`vosk-model-small-en-us-0.15`, about 30 MB) downloads the first time and is kept in the browser after that
  (IndexedDB); nothing you say leaves the device. It doesn't know “kingside” or “mishearing”: say “castles king
  side” and “undo”.

Reading moves aloud uses the system's voices. **Firefox on Linux** has none until speech-dispatcher and a voice
engine are installed (Arch: `sudo pacman -S speech-dispatcher espeak-ng`, then restart Firefox; test with
`spd-say hello`); the panel says so when there are no voices.

Either way the microphone has to be allowed for the site. The Docker build downloads the Vosk model from
alphacephei.com once (`scripts/fetch_voice_model.py`; Docker's cache keeps it) into `/srv/mpct/voice`, served at a
versioned `/voice/...` URL that browsers cache for good. If that download fails the build carries on and the offline
recogniser says the model isn't installed (typing still works); rebuild with internet access to fix it.
`VOICE_MODEL_DIR` overrides where the server looks.

## Deviation drill

**Deviation drill** (next to Position drill) trains spotting when the opponent leaves your repertoire. It runs on
the selected opening or one of its branches (5, 10 or 20 games). Missed deviations due for review come first (the
button shows how many: "Deviation drill (2 due)"), then the games.

- Each game follows one of your lines (at least 3 moves). In about half the games the opponent deviates at a random
  point after their first move: a move you haven't prepared for in that position (anywhere in the repertoire, same
  colour), from the explorer cache's popular moves (≥ 3% of games) and the engine's moves within 12% of their best.
  The engine checks each one, and **autopilot traps** — where your usual reply to the book move would give away 5%
  or more — are 3 times as likely to be picked.
- You just play. Your own moves before the deviation must be your line's: a wrong one is shown (with "good move,
  but not your line" when the engine says so) and counts against the line as a partial review (down a stage);
  clean runs change nothing. Another of your repertoire moves ends the game there.
- The game stops after your reply to the deviation. It's judged by the engine (within 5% of the best is good; a miss
  is confirmed with a deeper search): **spotted** (a good reply), **same move works** (your usual reply, still good),
  **autopilot** (your usual reply, now 5%+ worse) or **missed** (another move 5%+ worse). If the position is in your
  repertoire by another move order, your repertoire move counts as right. The engine's best is shown.
- Each deviation is kept (`deviation_items`, one per opening and position). Misses get their own schedule (same stages
  and rules as lines, first review tomorrow); facing one again, in a game or as a review, counts as a review.
- **Dashboard › Deviations** lists them (All / Misses / Due): the moves, your line's move, your reply and the
  verdict, the engine's best, times faced and when it's due. **Show**, **Add … to repertoire** (the engine's best, or
  your reply if it was good; nothing is added otherwise) and **Remove** (facing it again brings it back).

## Position drill

**Position drill** (under Train due / Train all) tests whether you know a position on its own, without the
move order as a crutch. It asks where the positions come from (the whole repertoire, both colours; the selected
opening; or one of its branch tags, from the tagged position on) and how many (10, 20 or 50; fewer if the scope
has fewer). Each one is set up on the board with no moves before it and your side to move; the starting position
is left out. Hints as in training: the piece after 2 wrong tries, the move after 3; **Show answer** gives it away
(counts as missed). Comments stay hidden until you've answered. After each answer: **Next position**, or **Play the
rest of the line** to carry on through one of the lines from there (not recorded).

The summary lists the positions you missed, with **Show** (leave the drill and put the line up to that position on
the board) and **Drill missed again**.

Practice only: schedules and streaks never change. Each answer is stored (`drill_attempts`); the API still folds
them into the dashboard's `problems` list (see Dashboard), though that list is no longer shown.

API: `GET /api/drill?repertoire_id=|opening_id=|tag_id=&count=` (random positions with the repertoire move(s), a
line through each and the SAN path to it), `POST /api/drill/results` (`{"results": [{opening_id, position_id,
expected_uci, correct, wrong: [uci, ...]}]}`).

## Dashboard

The **Dashboard** tab (top bar). At the top, always visible: the selected opening (or one branch of it) with
**Train due**, **Train weakest** (lines with a mistake in their last 5 reviews, weakest first, up to 15),
**Train all**, and **More** (Reset all lines, Delete all lines, Delete opening), then its stats: lines, due now,
next review, total reviews and accuracy (share of reviews without mistakes).

Below that, four sub-tabs (opens on Overview; after that the last one used is remembered per device; ← → move
between them):

- **Overview**: **Openings**, every opening in the repertoire (White first) with lines, due, accuracy and a
  learning-progress bar; click one to select it. With more than one opening, an **All openings** row on top totals
  the whole repertoire. **▸** next to an opening with branch tags opens its learning progress per branch; tap a
  branch to open that opening's Progress tab filtered to it. **Training activity**: a grid of the last 26 weeks (shade =
  reviews that day), your current and longest run of consecutive training days, and how many days you trained.
- **Lines**: sort (next review, weakest, lowest streak, move order), show (all, due, not reviewed yet, recent
  mistakes, bookmarked, paused) and search by move (`Bf5`, `3.e5`). Choices are remembered. Each line shows its next review,
  streak and last 5 results, with **☆** (bookmark), **Train**, **Show**, **Reset** (clears its history, due today)
  and **Delete**. On phones lines are cards. When Show or the search narrows the list, **Train shown (n)** trains
  exactly those lines in that order (**Train bookmarked (n)** with the Bookmarked filter).
- **Progress**: **learning progress**, lines by stage. New (never reviewed), learning (streak 0–1), known (2–4,
  comments hidden in training), mastered (5+, next review a month or more away). **By branch**: one stacked
  stage bar per branch tag, nested under its parent (a branch counts its sub-branches' lines too), its length set
  by the number of lines, with how many are due; lines in no branch come last. Tap a branch to show only its lines
  (tap again for all). **Lines by streak**: how many lines sit at each number of correct reviews in a row (new, 0×,
  1× … 5×, 6+×), with when each row is next due and a **Train** button for that row's lines. Tap a row's name to
  list its lines (moves, branch tags, next review; soonest first); tap a line to see it on the board.
  Training from here is revision: a line only moves up a row when it was due (see early reviews below).
  **Due over the next 2 weeks**:
  lines due each day (overdue lines count as today), plus how many are due later.
- **Gaps**: the repertoire gap finder (see below).

### Paused lines and repertoire checks

Pause branches you don't want to play for a while without losing them: **Pause line** on the board pauses every
line through the position, **Pause** on a dashboard line pauses just that one. A paused line keeps its moves, stage
and history, but isn't due, trained, drilled (position drill, deviation drill), counted in the stats, or treated
as your repertoire (transpositions, puzzles from your games, Games' compare with repertoire). The explorer still
lists its moves, greyed and dotted (*paused · n lines*), so you can browse them. Adding moves to a paused line keeps
it paused (the toast says so).

**Resume** (on the board in the paused branch, the Overview's **Paused branches** card, or **Lines › Show › Paused**)
makes the lines due today with the stage they had: get them right and they carry on up; a mistake drops them as
usual.

**Repertoire checks** (Overview): positions where it's your move and your live lines give more than one move,
across every opening of that colour in the repertoire (positions are matched whatever the move order). Their
replies branching is normal and never counts. **Keep Bb5** pauses the lines with the other move. The same check
runs when you resume (if it would clash: **Swap** pauses the live lines with the other move instead, **Resume
anyway** keeps both) and when you add a line (**Use the new move** pauses the lines with the old one, **Keep
both**). **Make this my move** (moves you keep playing instead) pauses your old branch.

### Bookmarks

Star a line to come back to it later or show someone: **☆** on its dashboard row, or **☆** next to Stop while
training it (one tap, no dialog, so the line carries on). A bookmarked line shows a ✎ note under its moves: tap it to
add or edit a short note (up to 500 characters). Bookmarks survive extending or resetting the line. Removing a
bookmark deletes its note, and asks first if there is one.
API: `PUT /api/lines/{id}/bookmark` with `{"note": "..."}` (bookmarks, or changes the note; empty = no note),
`DELETE /api/lines/{id}/bookmark`. Dashboard and training lines include `bookmarked` and `bookmark_note`.

**Early reviews.** Only a review of a line that is due (next review today or earlier) moves it up a stage, so
training lines early (Train all, Train weakest, a streak row, a single line) can't skip the waits. A clean early
review is recorded and counts towards accuracy, but the streak and next review stay as they were (the end card says
so); a mistake still resets the line, as always. The review API returns `early: true` for these.

Practice retries (of a line already played correctly) are left out of everything here. Hover or tap a bar, segment
or day for its numbers.

### Repertoire gaps

The **Repertoire gaps** card lists replies that strong players actually play but the selected opening doesn't
answer, from the Lichess opening explorer's masters database (over-the-board games between 2200+ players).

- **Check with Lichess masters** looks up every position in the opening where it's your opponent's move and your
  repertoire already has at least one reply. Line ends (where you chose to stop) and the starting position (an
  opening for Black answers one first move on purpose) aren't checked; the starting position is still looked up,
  for how often the first move is played. Answers are cached on the server for 180 days, so a position is looked up
  once; requests go one at a time, about a second apart, in the background (progress bar, **Stop**). A stopped or
  failed check keeps what it got, and **Check again** fetches only what's missing (e.g. after adding lines).
- A reply is covered if **any** opening of the same colour in the repertoire plays it from that position, so
  transpositions into your other openings aren't gaps.
- Shown: replies played in at least 5% of the position's masters games (2% / 10% in the menu; at least 5 games),
  most often met first: the chance of reaching the position (the masters share of each opponent move on the way,
  your moves always played) times the reply's share there. Each says what your repertoire plays there.
- **Show** puts the position and the reply on the board, so you can add a line from there with **Add line**.

Needs a Lichess personal API token on the server (the explorer has required one since 2026): create one, free with
no scopes, at https://lichess.org/account/oauth/token, add `LICHESS_TOKEN=lip_…` to `.env` and restart
(`docker compose up -d`). Without it the card says so and the button is off. `LICHESS_EXPLORER_URL` overrides the
explorer address (default `https://explorer.lichess.org`).

API: `GET /api/openings/{id}/gaps?min_share=5&min_games=5`, `POST /api/openings/{id}/gaps/check` (starts a
background check; 409 without a token or while one runs), `GET /api/explorer/status`, `POST /api/explorer/stop`.

## Your games explorer (board)

Under Masters, **Your games** does the same for your own games: from the board position, every move played next
in your OTB games, with how many games, the share, the results bar and your score with it ("+2 =1 −0", from the
side you played: your names are the ones set under Training → Puzzles → From your games). Positions match by position, so transpositions
count. **Include online games** adds the Online group. Below, the games that reached the position (latest 30),
each with what was played next; tap one to open it at that position. Tap a move to play it. Closed by default,
hidden while training, drilling, solving puzzles or playing the engine. The server replays the games once into
an index and rebuilds it when a game in those groups is added, changed or deleted.

API: `GET /api/games-explorer?fen=&groups=otb[,online]`, `GET /api/games/groups` (counts),
`category` on games (`otb|online|practice|other`; filter `?category=` on `/api/games`, `/api/games/players`,
`/api/pgn/games`; `category` in `POST /api/games`, `PATCH`, and `POST /api/games/import-pgn`).

## Masters explorer (board)

The **Masters** section on the board (under Branches; tap the heading to open or close it, remembered per device)
shows what strong players play from the board position, from the same Lichess masters database as the gap finder:

- **Moves**: each masters move with its number of games and share, a White-wins / draws / Black-wins bar and the
  players' average rating. Tap a move to play it. It works for any position, not just your repertoire.
- **Top games**: up to 15 of the strongest games that reached the position, with players, ratings, result, year and
  the move played there. Tap one to open it on the board at this position, in the game panel like a tournament
  game from the Wild tab: read-only, PGN download, and **Save to Games** to keep it as one of yours.
- Looked up only while the section is open, once the position has settled (stepping through moves quickly doesn't
  send a request per move), and kept for the session; the server caches each position for 180 days, shared with
  the gap finder (one lookup serves both). An opened game is fetched once and kept in `masters_games`.
- Hidden while training, drilling, solving puzzles or playing the engine, since it would give the answers away.

Needs the same `LICHESS_TOKEN` as the gap finder; without it the section says how to add one. If Lichess is busy
(HTTP 429) it says so with **Try again** rather than waiting a minute.

API: `GET /api/masters?fen=` (moves, totals and top games; 409 without a token, 502 if Lichess fails),
`GET /api/masters/games/{id}` (fetched from Lichess the first time), `GET /api/masters/games/{id}/pgn`,
`POST /api/masters/games/{id}/save` (copies it into Games; saving again opens the existing copy).

API: `GET /api/openings/{id}/dashboard` (stats, stages, forecast, problem positions (not shown since v0.25.3), lines),
`GET /api/repertoires/{id}/overview`, `GET /api/activity?tz=Europe/London&days=182`, `POST /api/lines/{id}/reset`, `POST /api/openings/{id}/reset`,
`DELETE /api/openings/{id}/lines`.

Training API: `GET /api/openings/{id}/training?mode=due|all` (or `line_id=`, or `line_ids=3,1,7` in that order) returns the lines to train;
`POST /api/lines/{id}/reviews` with `{"practice": false, "attempts": [{"ply": 2, "uci": "c7c6"}, ...]}` records a
finished line (the server checks each move against the line and updates the schedule).

## Repertoire in the wild

See when strong players reach your positions. Tournament games are fetched in the background from
[Lichess broadcasts](https://lichess.org/broadcast) and [The Week in Chess](https://theweekinchess.com) (TWIC), and
any game that reaches a branch you watch shows up in the **Wild** tab.

- **Watch a branch:** only branch tags can be watched. On the Board, go to a tagged position (or tag one under
  Branches) and tap **Watch in the wild** next to the tag's buttons. The button then shows how many games reach it;
  tap again to stop (the tag stays). Transpositions count: the position is matched, not the move order. Removing the
  tag removes the watch.
- **Wild tab:** the branches you watch, under their tag names (with game counts, **Games**, **Show**, **Rename** (renames
  the tag), **Unwatch**), and the games that reached them, newest first: players and ratings, event and round, result,
  and the branch and move where it came up. Each game is marked **New** until you open it, then **Viewed** with the
  date; **Not viewed** shows only the games you haven't opened. Filter by watched position, by rating (**A player 2000+** … **2700+**: at least one player rated that
  or higher; remembered, and the counts, the board's Watch button and the new-games count follow it), or search
  players and event. **Open** puts the game on the board at that
  position (the rest of the game follows, so you can step through it or review it with the engine), with the same
  details panel as your own games: players with ratings, event, date, result, plus round, site and source. The details
  are read-only, **PGN** downloads it, **Compare with repertoire** works as usual, and it stays open after a reload.
  **Save to Games** (on the row or in the panel) copies it into the Games tab; from the panel it then carries on as
  one of your games, editable, at the same move. The tab shows a count of new games since you last looked.
- **Fetching:** a minute after the app starts, then every 6 hours, or **Check now**. TWIC is fetched from 1 January
  2026 (`WILD_SINCE`): every issue since then, once each (a missed issue is picked up on the next run). Lichess offers
  only its recent broadcasts (5 pages of the list), so its history builds up from when fetching started. Finished
  broadcasts are fetched once, live ones again until they end. Unfinished games are skipped, and a game found in both
  sources is stored once.
- **Storage:** every game is kept, so the history grows over time: about 2 KB a game, roughly 0.5–0.6 GB for 2026 so
  far and maybe 1.5–2 GB a year after that. Each game keeps a hash of each of its first 20 moves' positions, so
  matching is one indexed lookup. The games are part of the database, so they're in backups and the test copy too.

Settings (environment): `WILD_FETCH=false` turns fetching off (the tab still works with games already stored),
`WILD_INTERVAL_HOURS` (default 6), `WILD_SINCE` (default 2026-01-01: how far back TWIC and Lichess are fetched).

If a site blocks the server's downloads, load a file by hand (a TWIC zip or any PGN):

```bash
docker cp twic1669g.zip mpct:/tmp/
docker compose exec mpct python -m app.tools.import_wild_pgn /tmp/twic1669g.zip
```

API: `GET /api/repertoires/{id}/watches`, `GET /api/openings/{id}/watches`, `PUT/DELETE /api/tags/{id}/watch`,
`DELETE /api/watches/{id}`, `POST /api/wild-games/{id}/viewed`, `GET /api/repertoires/{id}/wild-games?watch_id=&q=&min_elo=&unviewed=&limit=&offset=` (`min_elo` also on the watches and status calls),
`GET /api/wild-games/{id}` (with moves), `GET /api/wild-games/{id}/pgn`, `POST /api/wild-games/{id}/save`, `GET /api/wild/status?repertoire_id=&since=`,
`POST /api/wild/refresh`.

## Puzzles

**Training → Puzzles → Rated puzzles**: tactics from the [Lichess puzzle database](https://database.lichess.org/#puzzles) (CC0, about
6 million puzzles) with your own puzzle rating.

- **The database:** **Download puzzles** streams the compressed file (about 260 MB) from Lichess into Postgres in the
  background, with a progress bar: a few minutes, about 2 GB in the database. **Update puzzles** later replaces them
  with the latest file; your attempts and rating are kept. A failed download leaves the previous puzzles in place.
  By hand: `python -m app.tools.import_puzzles` (or give it a downloaded `.csv.zst` file).
- **Solving:** **Start puzzles** (any theme, or pick one) opens puzzle mode on the board, like training: the opponent's
  move is played, then it's yours, from your side of the board. The first wrong move fails the puzzle, as on Lichess
  (the rating change shows straight away); you can keep trying (after a second wrong try the piece to move is
  highlighted) or show the **Solution**. Any checkmate is accepted. **Skip** moves on (counts as failed if you'd
  started). After a puzzle: the result and rating change, its themes and opening, a link to the game on Lichess,
  **Next puzzle** and **Retry** (not rated). Once a puzzle is over the engine and move navigation are free, to look
  at it. While solving the engine, repertoire panel and other tabs are hidden.
- **Which puzzle:** a random one within 200 of your rating that you haven't tried (wider if none is left), skipping
  puzzles players voted down. Only the first go at a puzzle is rated.
- **Opening:** next to the theme, pick one of your openings or **A Lichess opening…** (type to search the families and
  variations; a family covers all its variations). Puzzles come from games Lichess tagged with that opening; about a
  third of puzzles have no opening tag. One of your openings matches the Lichess openings (from
  [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings), CC0, in `app/data/chess-openings`) of
  the named positions its lines pass through, skipping those your own moves alone lead on from (1.e4 in a Black
  Caro-Kann). The line under the picker lists what it matched. The choice is remembered and the Training hub's Start
  uses it too (**Change** there opens this page). Works with a theme.
- **Rating:** Glicko-2, starting at 1500 (shown with a ? while it settles, for your first few dozen puzzles); each
  attempt is a game against the puzzle's own rating, as on Lichess.
- **Tab:** your rating and record (today too), rating history (last rating of each day), themes to work on (rated
  results per theme once you've done 5, weakest first, with **Practise**), and recent puzzles with **Retry**.

### From your games

**Training → Puzzles → From your games** turns your own mistakes into puzzles.

- **Where they come from:** only games reviewed with the engine (see Engine review › Reviewed games). The card
  says how many of your games are reviewed, and **Review them** goes to the Games tab to review the rest. A move
  becomes a puzzle when it lost at least 20 points of winning chances (a mistake; 30 is a blunder), there was one
  clearly best move (20 points better than the next), the player wasn't already losing (under 15%), and it isn't a
  move from your repertoire. Both sides' mistakes are kept; the ones on your side are shown.
- **Which side was you:** the names you play under, set with **Change** (your Lichess username, your name in PGNs…);
  guessed from the name in most of your games until you set them. Changing them needs no new review. Reviewed games
  where neither player matches give no puzzles (the card counts them).
- **Practising:** spaced repetition, the same schedule as your repertoire lines. **Practise due** gives today's;
  **Practise all** the lot in random order; or **Practise** one from the list. The board starts just before your
  move, after the opponent's move: find the best one. Only your first go in a session counts; **Retry** is practice.
  Afterwards: when it's next due, what you played and what it cost, the engine's line, and **Open the game** at that
  move. **Remove** drops one that isn't useful, for good (reviewing the game again won't bring it back).

API: `GET /api/game-reviews/queue` (games without a current review), `POST /api/game-reviews/{game_id}`
(`{"moves", "movetime_ms", "accuracy": {"w", "b"}, "counts", "candidates"}`; `moves` must be the game's saved moves),
`GET /api/game-puzzles/status`, `PUT /api/game-puzzles/names` (`{"names"}`), `GET /api/game-puzzles?due=&game_id=`,
`POST /api/game-puzzles/{id}/reviews` (`{"correct"}`), `DELETE /api/game-puzzles/{id}`. Games include `review`
(accuracy, counts) when they have a current one.

The test-site refresh (`scripts/refresh_test_db.sh`) leaves the puzzle database out; download it there separately if
you want puzzles on the test site.

API: `GET /api/puzzles/status`, `POST /api/puzzles/import`, `GET /api/puzzles/themes`, `GET /api/puzzles/summary`,
`GET /api/puzzles/openings` (your openings with the Lichess openings they match, and every Lichess opening),
`GET /api/puzzles/next?theme=&exclude=&opening_id=&opening=` (`opening` = a Lichess tag such as
`Caro-Kann_Defense_Advance_Variation`), `GET /api/puzzles/{id}`, `POST /api/puzzles/{id}/attempts`
(`{"solved", "seconds"}`).

## Games

Games are kept in four groups, shown one at a time by the tabs at the top of the Games tab (with counts, the
last one remembered): **OTB** (your over-the-board games), **Online** (Lichess imports go here), **Practice**
(games saved from Play vs engine) and **Other** (masters and tournament games saved from the board or the Wild
tab, and anything else). New game and Import PGN put games into the group shown (or the one you choose in the
dialog); a game's **Group** in its details panel moves it. Search, filters, the player list and Export PGN all
work within the group. When the groups came in (v0.31.0), existing games were sorted automatically: Lichess
imports and Lichess/chess.com PGN events to Online, "Practice vs engine" or Stockfish games to Practice, copies
of masters/tournament games to Other, the rest to OTB.

The **Games** tab lists the group's games newest first (date, players with teams, competition, opening moves, result),
with a search box that matches players, teams and competition.

Filters under the search box narrow the list further, and are remembered on the device:

- **Player**: every name in your games, most games first (names match whatever their capitals). With a player
  chosen, **As White / As Black** appears, and the result filter becomes theirs: **Won**, **Lost**, **Drawn**.
- **Result** without a player: **White won**, **Black won**, **Draw**, or **Unfinished**.
- **Reviewed** / **Not reviewed** (has a current engine review).
- **Clear filters** resets them. Export PGN downloads exactly the filtered list.

- **New game** asks for the details (date defaults to today) and can keep the moves already on the board.
- **Import PGN** takes pasted text or one or more `.pgn` files (choose several at once; they're loaded one after
  another, and very large imports are sent in parts, split between games). Only the main line is kept; `WhiteTeam`/`BlackTeam`, `Event`
  and `Date` tags are read. Games already in the app (same players, date and moves) are skipped, and games with
  illegal moves are listed rather than imported.
- **Export PGN** downloads every game matching the search; **PGN** on a row downloads one game.
- **Open** loads a game on the board. A panel above the move buttons holds its details. Play or take back moves,
  edit the details and **Save**; unsaved changes are marked, and closing the game, starting training or leaving
  the page asks first. The open game is reopened after a reload. A reviewed game opens with its review showing:
  the evaluation graph, move marks and per-side summary, rebuilt from the saved analysis (no engine run).
- **Compare with repertoire** checks the game against the selected opening and reports where it left the book,
  whose move it was and what the repertoire plays, with **Show that position**.

### From Lichess

**From Lichess** opens a box with your latest finished games on lichess.org, fetched when it opens (and again
each time you come back to the Games tab while it's open). No password or token is needed: games are public, so
your **Lichess username** is enough. It's asked for the first time (**Change** next to it later), stored as an app
setting, and added to your names in games so puzzles know which side was you. `LICHESS_TOKEN` is sent when it's
set, because Lichess lets authenticated requests download faster; a refused token falls back to no token.

- Each row: when it was played (your time zone), players with ratings, speed and clock, rated or casual, the
  opening, length, and the result from your side (**Won** / **Lost** / **Drawn**), plus a link to it on Lichess.
- **Open** imports the game into Games (once: it's remembered by its Lichess id) and opens it on the board, ready
  for Review, Compare with repertoire and puzzles. A game you already had from a PGN (same players, date and moves)
  is linked rather than copied. Imported games show "Imported from Lichess · View on lichess.org" in the game panel.
- **Open latest** does that for your most recent finished game in one tap: play on Lichess, then come here.
- **Import N new games** imports every listed game that isn't in Games yet (one request). **Show more** lists
  50, then 100.
- Standard games and games from a set-up position can be imported; Chess960 and other variants, and aborted
  games, are listed but can't. Imported games: players as on Lichess (AI games as "Stockfish level N"),
  competition "Lichess · Blitz 3+2 · rated", date = the day the game started (UTC), main line only.

API: `GET /api/lichess/settings`, `PUT /api/lichess/username` (`{"username": "..."}`, `""` clears it),
`GET /api/lichess/games?max=20` (fetched from Lichess now, nothing stored; 409 without a username, 404 for an
unknown user), `POST /api/lichess/games/{id}/import` (`{game_id, created}`), `POST /api/lichess/latest`,
`POST /api/lichess/import-new?max=20`. Games carry `lichess_id`. `LICHESS_API_URL` (default `https://lichess.org`)
points elsewhere for tests.

API: `GET/POST /api/games` (`?q=` search; filters `player`, `color` = white|black (needs a player),
`result` = white|black|draw|unfinished or won|lost|drawn (needs a player), `reviewed` = yes|no),
`GET /api/games/players` (names with game counts), `GET/PATCH/DELETE /api/games/{id}`, `GET /api/games/{id}/pgn`,
`GET /api/pgn/games` (all matching games, same search and filters), `POST /api/games/import-pgn` (`{"pgn": "..."}`),
`POST /api/openings/{id}/check` (`{"moves": ["e2e4", ...]}`).

## Importing a Chessable course

A Chessable download of one JSON file per line (a folder or .zip with `course.json` and `<id>.json` files) is
turned into one course file with `python -m app.tools.combine_chessable download.zip` (the file is named after
the course).

**Manage repertoire and opening → Import Chessable course** creates an opening in the selected repertoire from a
Chessable course export (`.json`, with the course under `bookData`: its contents in `course` and one entry per
line, as the study page's `getGame` gives it). The file is read in the browser; you tick the chapters (the
introduction, quickstarter, model games and chapters missing from the course's current contents start unticked;
information pages are never imported, reference lines only if you tick that), name the opening (default: the
course's name, played from the course's side), choose what to do with the author's notes and whether to tag the
chapters. Only
the chosen lines' moves and notes are sent to the server (a few MB).

- Lines become normal repertoire lines, due today. Duplicates and lines that are the start of a longer one are
  merged; a line continuing one already in the opening extends it.
- The author's notes go into the repertoire's position comments, as plain text with sidelines in brackets. A note
  already there isn't added again, and a note that would take a comment past 10,000 characters is left out (and
  counted). Where a position already has a comment, **Author's notes** decides (remembered per device):
  - **add under my existing comments** (default): your text stays, the note goes under it;
  - **only where I have no comment**: positions you've commented are left exactly as they are;
  - **replace my existing comments**: your comment is swapped for the course's notes for that position;
  - **don't import**: no notes at all.
- Each chapter becomes a branch tag on the position where its lines part from the rest, so you can train or filter
  by chapter. Chapters whose lines part at move 1, or whose position is already tagged, are reported, not tagged.
- Importing again with the same opening name adds only what's new (an opening of that name for the other colour
  is refused). A report lists what was created, merged, extended and skipped.

About 10 s for a course of a thousand lines (positions, lines and comments are written in bulk).

API: `POST /api/repertoires/{id}/import-course` (`{"name", "lines": [{"game": {...}}, ...], "chapters": [{"id", "title"}],
"comments": true, "tags": true}`).

## Training tab (courses)

The **Training** tab is for courses that aren't openings: tactics, strategy, endgames. Each course is worked
through in order, move by move, on the board.

- **Import Chessable course** reads the same course file as the opening import (see below for turning a download
  of one file per line into one file). Name the course, choose its kind (Tactics / Strategy / Endgames / Other,
  guessed from the name) and tick the chapters. Lines may start from any position and be for either side.
  Importing the same course again updates titles, moves and notes and adds what's new; your progress is kept,
  except for exercises whose moves changed (they're new again).
- The tab is one page (**Overview**, with links to its three sections), and each family looks different on purpose:
  - **Up next**: one suggestion from each: your Woodpecker cycle (or a course to continue), your own puzzles when
    due (else rated puzzles), and the endgame drill you're furthest from mastering.
  - **Puzzles** (amber): your rating with its change this week and trend line, rated puzzles (theme, Start, your
    weakest themes), from your games (due count, Practise due, Manage), and your recent puzzles as boards (click to
    try one again). **All puzzle stats** and **Manage** open the full puzzle pages (database download, rating
    history, themes, your names); they used to be a tab of their own and a saved Puzzles view opens there.
  - **Courses** (blue; Woodpecker purple): a shelf of covers with a progress ring each (Woodpecker: the cycle),
    filter chips by kind, **Import course**.
  - **Endgame drills** (teal), apart from endgame courses: one tile per drill with its pieces, level (New /
    Learning / Solid: 3 of the last 5 passed / Mastered: the last 5 passed) and the last 8 results.
- A course, a drill or the puzzle pages open as their own page with a breadcrumb back (the page is remembered).
  **Edit** on a course renames it, changes its kind, resets progress or deletes it.
- A course shows its progress (solved, missed, to do) and its chapters; open a chapter to see its exercises
  (green solved, red missed) and click one to start from there. **Start / Continue** goes through the exercises
  not solved yet in course order; **Retry missed** goes through the missed ones; each chapter has its own
  **Start**.
- On the board you play the side the exercise is for; the other side's moves are played for you. A wrong move:
  try again. A second wrong move at the same point shows the right one (an arrow, then it's played) and you carry
  on. **Show move** does the same straight away; **Skip** moves on without recording anything. Any wrong or shown
  move makes the exercise *missed*; otherwise it's *solved*. A checkmate other than the course's on the last move
  is accepted.
- The author's notes appear beside the board as each move is played (the start note straight away), so they don't
  give the answer away. Information pages are shown whole; reference lines are stepped through with
  **Next move** (or **→**) and aren't tested.
- While solving, navigation and the engine are off; once an exercise is finished you can step through it and
  analyse.

### Endgame studies

**Endgame studies** on the Training page (after the drills, its own section and page, apart from courses) is your
own database of composed studies, imported from PGN files. Each game is one study: from its start position (the
`FEN` tag) you play the side to move, the other side's moves are played for you, and the main line is the
composer's solution. Solving works like a course exercise: a wrong move, try again; a second one (or **Show
move**) shows the answer and the study counts as missed.

- **Import PGN** (on the page) reads the file on the server first and shows what's in it by kind of ending; name
  the collection (the file name to start with) and tick the kinds to import. A study is matched by its start
  position and solution, so importing the same file (or a bigger collection holding the same studies) again
  updates them and keeps your progress and favourites. Games with no moves or an illegal start position are
  skipped and listed. Up to 150,000 studies a file (HHdbVII has about 103,000). A free sample to start with:
  [sample.pgn](https://gadycosteff.com/cql/sample-pgn.html), about 200 studies from HHdbVI.
- **Kinds of ending** (by the material at the start): Pawn endings, Minor piece endings, Rook endings, Rook and
  minor piece endings, Queen endings, Many pieces (more than 8 besides kings and pawns).
- **What's shown**: a title from the composer, year and material ("Reti, Richard, 1921 · P v P"), the task ("White
  to play and draw": from the `Black` tag in HHdb-style files, where `White` is the composer and `Black` "Win" /
  "Draw", else from the result) and the source. The start note says the task and source; comments after moves
  appear after those moves; a sideline appears after the main move it replaces, so it never gives the answer away.
- **The page**: Start (the studies matching the filters: new first, then missed, then solved), Random study,
  filters (kind of ending, win or draw, progress, favourites, search by composer, source or material such as
  `R+P v B`), the list with a small board, task, status and star per study (50 at a time, **Show more**), and the
  collections (each can be deleted, with its progress and favourites).
- **Favourites**, like bookmarked lines: ☆ on a study in the list or while solving it (next to Stop). A favourite
  can have a note (tap **Add a note** under it); removing a favourite with a note asks first. The **Favourites**
  filter lists them most recent first; **Start** with it on goes through them.
- The hub's section has a tile per kind of ending (share solved) and a Favourites tile; each opens the page filtered.
- Time spent solving counts as Endgames in the Stats tab.

API: `POST /api/studies/preview` (`{"pgn"}`), `POST /api/studies/import` (`{"pgn", "collection", "groups"}`),
`GET /api/studies/summary`, `GET /api/studies` (filters `group`, `stipulation`, `status` (new / solved / missed /
unsolved), `favourites`, `q`, `collection`; `offset`, `limit`), `GET /api/studies/queue` (same filters, `random`,
`limit`), `GET /api/studies/{id}`, `POST /api/studies/{id}/attempt`, `PUT|DELETE /api/studies/{id}/favourite`
(`{"note"}`), `DELETE /api/studies/collections/{name}`.

### Endgame drills

In **Endgame drills** on the Training page, in four groups:

- **Basic mates**: Queen mate (K+Q v K), Rook mate (K+R v K), Two bishops (K+B+B v K), Bishop and knight (K+B+N v K).
- **Pawn endings**: King and pawn (K+P v K, win), Réti manoeuvre (K+P v K+P, defend: Réti's 1921 study and its
  mirror images), Wrong rook pawn (lone king v K+B+rook pawn with the wrong bishop, defend: get to the corner).
- **Rook endings**: Lucena position (win: build a bridge), Philidor position (defend: third-rank defence),
  Vančura position (defend: attack the rook pawn from the side).
- **Queen and minor pieces**: Queen v pawn on the 7th (win the pawn; centre and knight pawns), Queen v rook (win
  the rook), Rook v bishop (defend: the right corner).

Win drills pass by mating, queening (Lucena, K+P) or winning the material (Q v P, Q v R) with the win kept.
**Defend drills** pass by holding the draw for a set number of your moves (12 to 20) or reaching a draw by the
rules; Stockfish plays the attacking side (the tablebase would only shuffle in a drawn position) and the tablebase
checks every move of yours: one that turns the draw into a loss ends the attempt (take back to carry on as
practice; **Hint** shows a drawing move). The named endgames' positions are random variations of the pattern
(files, sides, the pieces' squares, either colour) made on the server (`GET /api/endgames/position/{drill}`) and
kept only when the tablebase agrees on the result and some of your moves would spoil it. Each has a guide (**How
it works**), three steps and the classic key position (**Play this position** tries it). A drill's page has **New random
position**, the method (three steps; the mating corners for B+N), your mastery level, results and a chart of
moves used against perfect play and the 50-move limit, and your recent starting positions as boards (**Again**
replays one).

- Every **New position** is random. Mates: you (White or Black) to move, the lone king in the middle, nothing of
  yours hanging, the bishops on opposite colours. K+P v K: the server makes realistic candidates (your king near
  the pawn, theirs near its path) and keeps one the tablebase says is won with **at most two winning moves**, so
  it needs the opposition or the key squares.
- The defence is perfect: the [Lichess tablebase](https://tablebase.lichess.ovh) (Syzygy, up to 7 pieces, no token)
  through `GET /api/tablebase`, which picks the longest resistance. The panel shows your moves, the 50-move count
  and how many moves perfect play needs. **Hint** shows a winning move (counted); **Give up** ends the attempt.
- Pass: mate before the 50-move rule (mates), or queening with the win still there (K+P). A move that lets the win
  go (a draw now, a piece left hanging, stalemate, a third repetition, or no mate within 50 moves any more) ends the
  attempt as not passed and is pointed out; **Take back and carry on** shows a winning move and lets you play on as
  practice (not recorded).
- If the tablebase can't be reached, Stockfish defends instead (no hints, slips not pointed out); K+P positions
  need the tablebase. `LICHESS_TABLEBASE_URL` overrides the address (tests use `tests/e2e/fake_tablebase.py`).
- Stats per drill (attempts, % passed, best and average moves against perfect play, time):
  `GET /api/endgames/stats`; `GET /api/endgames/kp` (a K+P position), `POST /api/endgames/attempts`.

### Woodpecker Method

A course in the Woodpecker group (a name with "Woodpecker" is put there on import) is solved in **cycles**: the
whole set of puzzles (or the chapters you choose for that cycle, e.g. only the easy ones) in course order, then
the same set again, faster, each cycle aiming at half the days of the one before.

- **Start cycle N** asks for a target in days (28 offered for the first; after that half the days the last cycle
  took, rounded up) and the chapters. One cycle at a time; **Abandon cycle** deletes the current one.
- Cycles come in **sets**. **Start a new set** begins again at cycle 1 (say the easy chapters first, then a set
  with every puzzle), with its own numbering, halving targets and history; a cycle still open ends where it
  stands and is kept (shown as "ended early"). With more than one set, chips under the hero switch between them;
  an earlier set is read only, there to look back on. Abandoning a set's first cycle removes the set.
- Every puzzle is timed, from the moment your first move is due to the end. Only the first go at a puzzle in a
  cycle counts (solved or missed, and its time); **Retry** afterwards is practice. **Skip** leaves it for later in
  the cycle. **Pause** (or **P**) stops the clock and hides the board. With **Next puzzle automatically** a solved
  puzzle moves straight on. A missed puzzle offers **Count as correct**: when your answer was another solution
  the course doesn't give, it counts that go as solved (time unchanged; works on the cycle's last puzzle too).
  The cycle finishes by itself with its last puzzle. Information pages and reference
  lines aren't puzzles and are left out.
- The page leads with the book and one ring per cycle, then the current cycle (done, accuracy, total time, time a puzzle, days against the target, pace:
  puzzles ahead of or behind the target pace and how many a day finish on time, time left at your average; the
  mark on the bar is where target pace would be), every cycle side by side (days against target, accuracy, time,
  time a puzzle and its change from the cycle before), and **Puzzle times**: each puzzle's time per cycle (✗ =
  missed), slowest or most missed first, with **Practise** to solve one now (not recorded in a cycle). Also the
  **halving staircase** (days per cycle against each target, the next targets halving), the cycle **by chapter**,
  and the **puzzle map**: one square per puzzle, coloured by its time in the cycle (under 15 s, up to 60 s, over,
  missed, not yet); click one to practise it.

API: `GET /api/courses`, `POST /api/courses/import`, `GET|PATCH|DELETE /api/courses/{id}`,
`POST /api/courses/{id}/reset` (`{"chapter_id": null}` = the whole course), `GET /api/exercises/{id}`,
`POST /api/exercises/{id}/attempt` (`{"solved": true}`); Woodpecker: `GET /api/courses/{id}/woodpecker` (cycles,
current cycle, puzzles still to do), `POST /api/courses/{id}/woodpecker/cycles` (`{"target_days": 14,
"chapter_ids": null, "new_set": false}`); the overview and times take `?set=N` (default: the latest set), `DELETE /api/woodpecker/cycles/{id}` (the latest only),
`POST /api/woodpecker/cycles/{id}/attempts` (`{"exercise_id": 1, "solved": true, "seconds": 12.5}`; a second go
isn't stored), `POST /api/woodpecker/cycles/{id}/attempts/{exercise_id}/accept` (a missed first go counted as
solved), `GET /api/courses/{id}/woodpecker/times`.

## Stats (time spent)

The **Stats** tab shows where your time goes: a period's total (Today / 7 days / 30 days / All
time) split by category — **openings**, **tactics**, **endgames**, **strategy**, **games** and
**analysis** — the last 30 days as stacked bars (hover a day for its split, or show them as a
table), and a breakdown by activity with the openings, courses and drills you spent it on.

**Opening recall** (below the time) checks FSRS against your results: for each stage, how many of that stage's
**due** line reviews came back right, FSRS's average predicted chance for them (a tick on the bar), the typical
actual gap since the line's previous review, and a verdict: **as predicted** (within 5 points), **lower** or
**higher than predicted**, under 20 reviews too few to tell; stage 0 is the first go at new lines. Early reviews,
relearning reviews (summarised underneath) and practice don't count. Opening and branch pickers (`recallScope`),
90 days / All time (`recallPeriod`), a table view, and the Scheduling settings. `GET /api/recall?days=&opening_id=&tag_id=`.

Time counts while the app is visible and you've clicked, typed, scrolled or moved the mouse in
the last **2 minutes**; a hidden tab or an idle one isn't counted. What counts as what:

| On screen | Category · activity |
| --- | --- |
| Opening training, position drills | Openings · opening training / position drills (with the opening) |
| The board with an opening chosen; Dashboard; Wild | Openings · repertoire & board / dashboard / wild |
| Rated puzzles, puzzles from your games, Woodpecker cycles | Tactics |
| A course | By its kind: tactics → Tactics, strategy → Strategy, endgame courses → Endgames, other → Analysis |
| Endgame drills | Endgames (with the drill) |
| Playing the engine, an engine review, a game open on the board, the Games list | Games |
| The board with no opening chosen | Analysis |
| The Training hub, Stats | not counted (choosing, not training) |

The browser keeps a stretch per activity (a new one when the activity or the day changes, or
after being idle) and sends it every 30 seconds, when it ends and when the page is hidden.
Before tracking began, the only times kept were per attempt for rated puzzles, Woodpecker
puzzles and endgame drills: those are included up to the first tracked stretch (each capped at
10 minutes, in case it was left open), so your history isn't empty.

`POST /api/time` (`{"key", "category", "activity", "detail", "started_at", "seconds"}`; the same
key updates the stretch and never lowers its time), `GET /api/time?tz=Europe/London` (seconds
per local day, category, activity and detail).

## Practical choices

The **Practical** tab looks through an opening (or one branch of it, by branch tag) for moves that take the
opponent into sharp territory, even at an engine cost. Everything comes from the engine's evaluations (no model
of the opponent, no game data), so niche and never-played lines are fine. For every position in your lines where
it's your move, each candidate move (the engine's best 8 and your repertoire's) gets, from the engine's best 8
replies to it, in winning chances (0-100):

- **Eval**: the engine's evaluation after the move and their best reply, in pawns from White's side; **Engine**:
  the same as your winning chances; **Cost**: winning chances given away against the engine's best move (near
  equality a pawn is about 9 points). Moves costing more than the chosen limit (8, 15 or 25) aren't listed.
- **Good replies**, **gap** and **sharpness** are measured at each of their decisions, following 1, 2 or 3 of
  them (the **Follow** setting, 3 by default). Every good reply of theirs is followed (with your best answer), so
  a decision covers all the positions they can reach by playing only good moves, taken worst case for you: the
  most good replies, the smallest gap and sharpness. (Only the first two good replies are followed: with more,
  the move can't be a sharp alternative anyway.)
  - **Good replies**: how many of their replies stay within 7 points of their best at each decision, shown as a
    chain, e.g. "3 → 1 → 1" (1 = an only move, r = a recapture). Tap it to see the main line on the board. To save
    engine time, a move other than yours stops being followed as soon as it has more than two good replies at a
    decision, or costs more than the chosen limit (shown as "8 → …"); your own move is always followed to the end
    (along the engine's main line only, after a decision with more than two good replies).
  - **In a row**: how many only moves they face one after another from the start (recaptures skipped).
  - **Gap**: how many points worse their second-best reply is than their best, at the sharpest decision.
  - **Sharpness**: how many points worse their other top replies are than their best, on average, at the sharpest
    decision. Recaptures (your move takes something and their best is simply to take back) are obvious, so they're
    never the sharpest point; a move that only leads to recaptures is marked *recapture*.

**Sharpest alternatives** is a table of moves you don't play yet, at least as sharp as yours (unless yours only
leads to recaptures), where the line was followed through all of the chosen decisions, they have at most two good
replies at every one of them, and at one (not a recapture) their second-best is at least 5 points worse. Columns: after (the move that led there; hover for the whole line), the
move and the one it replaces, **break-even**, sharpness, yours, the difference, good replies, in a row, gap, cost,
the evals of the suggestion and of your move, the **eval change** (suggestion minus yours, pawns from White's side,
green when better for you, red when worse), the **depth** searched and **seen**.

**Break-even** puts the trade-off in one number: how often they'd have to miss their best reply (playing their
second-best instead), at each of their decisions along the engine's main line (their best reply, your best answer), for the suggestion to score better than your
move. A line's value at miss rate p adds up, decision by decision, the chance of reaching it times p times your
winning chances after their second-best there, plus the chance of getting through every decision times your
winning chances at the end (recaptures are never missed). Break-even is the smallest p where the suggestion's value
is at least yours (found by scanning, then bisection). With one decision this is
(A − B) / ((A − B) + (B2 − A2)), A and A2 your winning chances after your move and their best / second-best reply,
B and B2 the same for the suggestion. **free** = at least as good as yours even if they find every best move;
**never** = no miss rate makes it better. The table is sorted by it, lowest first; tap a heading to sort by
another column.

**Same line**: a suggestion can be later in the same line as another (changing the earlier move means the later
position never comes up), so you'd only change one move per line. Next to the position, **↑n** counts the other
suggestions earlier in its line, **↓n** those later in it (and **=n** others in the same position); tap the mark to
highlight them (the tapped row blue, earlier ones copper, later ones green, the rest dimmed), or tap the **After**
heading to sort by line so each line's suggestions sit together, earliest first.

**Every position** lists the positions searched, folded to one line each: the move that led there, your move with
its good replies decision by decision, and how many other moves stay sharp all the way (named). Tap one (or **Open
all**) for its table of every move checked: eval, engine, cost, good replies, in a row, gap, sharpness, depth and
their replies. **How to read it** is folded too.

**Seen**: opening a suggestion on the board (tapping it, here or in a position's table) ticks it as seen, kept on
the server (`practical_seen`) so it shows on every device; tap the tick to undo. Seen rows are dimmed, and **Hide
the ones you've seen** leaves them out.

The engine runs in the browser (Stockfish), searching every analysis to the chosen depth: 12, 16 (default), 20 or
24 half-moves, with 8 lines at once, about 9 analyses a position. A 30-second limit per analysis stops a hard
position from stalling the run; the **Depth** column (and each position's heading) shows how deep each line
actually got, in amber when the limit stopped it short. Lines are saved on the server (`practical_evals`) with
their depth, so running the same branch again at the same or a lower depth is quick. A search the 30-second limit
stopped short is saved with the depth it was asked for too (`asked_depth`), so it isn't searched again (it would
stop at the same limit). Saved lines are looked up in batches (every position of the branch at the start, then each
position's moves, then each of their decisions), not one request per position.

### Check my moves

**Look for → Moves below the engine's best** switches the tab to a quicker check: for every position in the opening
(or branch) where it's your move, your repertoire's move against the engine's best there, highlighted when it gives
away more winning chances than the **Flag when it costs** limit: more than 2, 5 (default; what Lichess calls an
inaccuracy), 10 (a mistake) or 15 points (a blunder). Only the position itself is searched (the engine's top 3 moves,
to the chosen depth); a move of yours outside those 3 is scored from a search of the position after it. Columns:
after, **yours** (with where the engine ranks it: best, 2nd, 3rd or "not top 3"), the **engine's best** ("same" when
it's yours; tap it to see the engine's line on the board, which ticks it as seen), **cost**, both evals, depth and
seen. Sorted costliest first; **Only the flagged ones** hides the rest. A position with two repertoire moves (a
transposition) gets a row for each. It shares the saved engine lines with the sharpness search, so a branch already
analysed there is checked without the engine. The scoring is `checkMoves` in `web/js/practical-core.js`.

API: `GET /api/practical/positions?opening_id=&tag_id=`, `POST /api/practical/evals/lookup`
(`{"fens", "multipv", "movetime_ms"}`), `POST /api/practical/evals`, `POST /api/practical/seen/lookup` (`{"keys"}`),
`PUT|DELETE /api/practical/seen` (`{"key", "uci"}`).

## Importing from the desktop app

`app/tools/import_legacy.py` copies the openings, lines and position comments from a PyQt MPCT repertoire file
into a new repertoire. Review history isn't imported: every line starts fresh and is due today. Move names are
regenerated from the moves (fixing the legacy extension bug), positions are re-keyed (fixing the en passant
bug), duplicate or overlapping lines are merged and illegal ones reported.

On the server, copy the file into the container and run it (dry run first):

```bash
docker cp Main.db mpct:/tmp/Main.db
docker compose exec mpct python -m app.tools.import_legacy /tmp/Main.db --repertoire Main --dry-run
docker compose exec mpct python -m app.tools.import_legacy /tmp/Main.db --repertoire Main
```

`--replace` overwrites an existing repertoire of that name; `--no-comments` skips comments.

The same tool recognises the legacy games file and imports every game (players, teams, competition, date,
result, moves). `--repertoire` isn't needed, and reruns skip games already imported:

```bash
docker cp Games.db mpct:/tmp/Games.db
docker compose exec mpct python -m app.tools.import_legacy /tmp/Games.db --dry-run
docker compose exec mpct python -m app.tools.import_legacy /tmp/Games.db
```

## Run locally

```bash
python -m venv .venv && source .venv/bin/activate   # fish: source .venv/bin/activate.fish
pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/mpct   # fish: set -x DATABASE_URL ...
alembic upgrade head
uvicorn app.main:app --reload --port 8010
# open http://localhost:8010
```

Without `DATABASE_URL` the board still works; the repertoire API answers 503.

For offline hands-free recognition locally (Firefox), fetch the speech model once and point the server at it:
`python scripts/fetch_voice_model.py ./voice` then `VOICE_MODEL_DIR=./voice` (fish: `set -x VOICE_MODEL_DIR ./voice`).

## Database changes

Models live in `app/db/models.py`. After changing them:

```bash
alembic revision --autogenerate -m "describe the change"   # review the generated file in app/db/migrations/versions/
alembic upgrade head
```

The container runs `alembic upgrade head` on every start, so deploying a new version applies its migrations.

## Tests

```bash
TEST_DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/mpct_test pytest   # backend
npm test         # frontend game-state logic (Node 20+, no npm install needed)
```

The database tests drop and rebuild the schema of `TEST_DATABASE_URL`, so they refuse to run unless its
database name contains `test`. Without it set, they're skipped.

Browser checks against a running copy (the repertoire suite needs an empty database):

```bash
npm i --no-save playwright && npx playwright install chromium
MPCT_URL=http://localhost:8010/ node tests/e2e/board.e2e.cjs
MPCT_URL=http://localhost:8010/ node tests/e2e/sounds.e2e.cjs      # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/repertoire.e2e.cjs   # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/training.e2e.cjs     # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/dashboard.e2e.cjs    # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/tags.e2e.cjs         # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/importopening.e2e.cjs # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/transpose-opening.e2e.cjs # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/engine.e2e.cjs       # runs the real engine
MPCT_URL=http://localhost:8010/ node tests/e2e/games.e2e.cjs        # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/play.e2e.cjs         # empty database, real engine
MPCT_URL=http://localhost:8010/ node tests/e2e/gamefilters.e2e.cjs   # empty database (filters; reviewed game shows its graph)
MPCT_URL=http://localhost:8010/ node tests/e2e/drill.e2e.cjs        # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/continue.e2e.cjs     # empty database, real engine (play on after a line)
MPCT_URL=http://localhost:8010/ node tests/e2e/insights.e2e.cjs     # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/bookmarks.e2e.cjs    # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/paused.e2e.cjs       # empty database (paused lines, repertoire checks)
MPCT_URL=http://localhost:8010/ node tests/e2e/review.e2e.cjs       # empty database, real engine
MPCT_URL=http://localhost:8010/ node tests/e2e/pass.e2e.cjs         # empty database (passing a move)
# empty database, server started with WILD_FETCH=false; loads games with the import tool:
MPCT_URL=http://localhost:8010/ MPCT_DATABASE_URL=postgresql+psycopg://... node tests/e2e/wild.e2e.cjs
MPCT_URL=http://localhost:8010/ MPCT_DATABASE_URL=postgresql+psycopg://... node tests/e2e/puzzles.e2e.cjs   # empty database
MPCT_URL=http://localhost:8010/ MPCT_DATABASE_URL=postgresql+psycopg://... node tests/e2e/puzzleopenings.e2e.cjs   # empty database
MPCT_URL=http://localhost:8010/ node tests/e2e/gamepuzzles.e2e.cjs  # empty database, real engine (reviews + puzzles)
# empty database; the server talks to the fake explorer (python tests/e2e/fake_explorer.py 8099 &) and is
# started with LICHESS_TOKEN=lip_e2e LICHESS_EXPLORER_URL=http://127.0.0.1:8099:
MPCT_URL=http://localhost:8010/ node tests/e2e/gaps.e2e.cjs
MPCT_URL=http://localhost:8010/ node tests/e2e/masters.e2e.cjs
# the fake also plays Lichess (user JasonS); server started with LICHESS_API_URL=http://127.0.0.1:8099
# (restart the fake between runs: some checks count its requests):
MPCT_URL=http://localhost:8010/ node tests/e2e/lichess.e2e.cjs
MPCT_URL=http://localhost:8010/ node tests/e2e/studies.e2e.cjs      # empty database (endgame studies: import, filters, favourites, solving)
MPCT_URL=http://localhost:8010/ node tests/e2e/practical.e2e.cjs    # empty database (Practical tab, real engine)
MPCT_URL=http://localhost:8010/ node tests/e2e/courseimport.e2e.cjs  # empty database (COURSE_FILE=export.json also imports a real one)
MPCT_URL=http://localhost:8010/ node tests/e2e/courses.e2e.cjs      # empty database (Training tab)
MPCT_URL=http://localhost:8010/ MPCT_DB=… node tests/e2e/stats.e2e.cjs  # empty database (time tracking, Stats tab, recall)
MPCT_URL=http://localhost:8010/ MPCT_DB=… node tests/e2e/transposetrain.e2e.cjs  # empty database (transpositions, good-but-not-your-line; real engine)
MPCT_URL=http://localhost:8010/ MPCT_DB=… node tests/e2e/devdrill.e2e.cjs  # empty database (deviation drill, Deviations tab; real engine)
MPCT_URL=http://localhost:8010/ node tests/e2e/endgames.e2e.cjs     # empty database; app run with LICHESS_TABLEBASE_URL=http://localhost:8098 and tests/e2e/fake_tablebase.py running (FAKE_TB_PID=<its pid> also checks the Stockfish fallback)
MPCT_URL=http://localhost:8010/ node tests/e2e/mygames.e2e.cjs      # empty database (game groups, Your games explorer)
MPCT_URL=http://localhost:8010/ node tests/e2e/handsfree.e2e.cjs    # empty database (fake speech in and out)
# optional, real speech through the offline recogniser: server with VOICE_MODEL_DIR set, WAVs made with espeak-ng
MPCT_URL=http://localhost:8010/ node tests/e2e/voskvoice.e2e.cjs
```

## Deploy on the home server

The server runs Postgres, Caddy and cloudflared from the Compose project in `~/docker`; MPCT is a
separate Compose project in `~/docker/mpct` that joins the same Docker network.

1. **Clone** (read-only deploy key on the server)

   ```bash
   cd ~/docker && git clone git@github.com:Shark1894/MPCT2.git mpct && cd mpct
   cp .env.example .env
   ```

2. **Join the shared network.** Create `docker-compose.override.yml` (git-ignored) with the network
   cloudflared/Caddy/Postgres use (`docker inspect cloudflared` shows it):

   ```yaml
   services:
     mpct:
       networks: [default, homeserver]
   networks:
     homeserver:
       external: true
       name: docker_default
   ```

3. **Create the database** (once). Postgres runs in the `postgres` container:

   ```bash
   MPCT_DB_PASSWORD=$(openssl rand -hex 24)
   docker exec -i postgres psql -U jason -d postgres -v pw="$MPCT_DB_PASSWORD" < scripts/create_database.sql
   echo "DATABASE_URL=postgresql+psycopg://mpct:$MPCT_DB_PASSWORD@postgres:5432/mpct" >> .env
   ```

4. **Start**

   ```bash
   docker compose up -d --build
   curl -s localhost:8010/api/health   # {"status":"ok","version":...,"database":"ok"}
   ```

   Tables are created and migrated automatically on start. The published port is bound to
   `127.0.0.1` only.

5. **Route the subdomain.** Caddy (`~/docker/Caddyfile`):

   ```
   http://chess.sharkeyhome.co.uk {
   	reverse_proxy mpct:8000
   }
   ```

   Cloudflare tunnel: a published-application route `chess.sharkeyhome.co.uk` → `http://caddy:80`.
   Cloudflare Access: a self-hosted application for the hostname with an Allow policy for your email only
   (one-time PIN login). The app itself has no login.

6. **Update later:** `cd ~/docker/mpct && git pull && docker compose up -d --build`. Static files are served
   from a URL containing a hash of their contents (`/assets/<build>/...`), so no browser or Cloudflare cache
   can serve an old copy; the page itself is never cached. `/api/health` shows the current `build`.

## Test environment

A second copy of the app at `chess-test.sharkeyhome.co.uk` for trying new work before it reaches the live
site. It runs the `dev` branch against its own database (`mpct_staging`), filled on demand with a copy of
live data. Its pages have an orange top bar, a TEST badge and a "TEST ·" tab title.

Workflow: commit to `dev` → deploy and try it on test → merge `dev` into `main` → deploy live.

| | Live | Test |
| --- | --- | --- |
| Clone (on the server) | `~/docker/mpct` on `main` | `~/docker/mpct-test` on `dev` |
| Compose file | `docker-compose.yml` | `docker-compose.test.yml` (selected by `COMPOSE_FILE` in `.env`) |
| Service / container | `mpct` | `mpct-test` |
| Host port | 8010 | 8011 |
| Database / role | `mpct` | `mpct_staging` (cannot connect to `mpct`) |

The test service is deliberately not called `mpct`. Compose adds each service name as a DNS alias on the
shared network, so two services named `mpct` would let Caddy's `reverse_proxy mpct:8000` reach either one.
The database name avoids "test" because the pytest suite wipes any database whose name contains it.

### One-time setup

1. **Clone the dev branch** (the same read-only deploy key works):

   ```bash
   cd ~/docker && git clone -b dev git@github.com:Shark1894/MPCT2.git mpct-test && cd mpct-test
   printf 'COMPOSE_FILE=docker-compose.test.yml:docker-compose.override.yml\nMPCT_PORT=8011\n' > .env
   ```

2. **Join the shared network.** `docker-compose.override.yml` (git-ignored), naming the test service:

   ```yaml
   services:
     mpct-test:
       networks: [default, homeserver]
   networks:
     homeserver:
       external: true
       name: docker_default
   ```

3. **Create the test database** and copy live data into it:

   ```bash
   MPCT_DB_PASSWORD=$(openssl rand -hex 24)
   docker exec -i postgres psql -U jason -d postgres -v pw="$MPCT_DB_PASSWORD" < scripts/create_staging_database.sql
   echo "DATABASE_URL=postgresql+psycopg://mpct_staging:$MPCT_DB_PASSWORD@postgres:5432/mpct_staging" >> .env
   scripts/refresh_test_db.sh
   ```

4. **Start:**

   ```bash
   docker compose up -d --build
   curl -s localhost:8011/api/health   # ... "environment":"test", "database":"ok"
   ```

5. **Route the subdomain.** Add to `~/docker/Caddyfile`, then restart Caddy (a second or two of downtime
   for everything behind it):

   ```
   http://chess-test.sharkeyhome.co.uk {
   	reverse_proxy mpct-test:8000
   }
   ```

   ```bash
   docker restart caddy
   ```

   Cloudflare tunnel: add a published-application route `chess-test.sharkeyhome.co.uk` → `http://caddy:80`.
   Cloudflare Access: add `chess-test.sharkeyhome.co.uk` as a second hostname on the existing MPCT
   application (or a new application with the same Allow policy). **Do this before the tunnel route goes
   live**, or the test site is briefly public.

### Day to day

```bash
cd ~/docker/mpct-test && git pull && docker compose up -d --build   # deploy the latest dev to test
cd ~/docker/mpct-test && scripts/refresh_test_db.sh                 # reset test data to a copy of live
```

The refresh only reads live (`pg_dump`). It replaces everything in the test database, stops the test
container while it does, and starts it again so the `dev` branch's migrations run on the fresh copy. Test
and live keep separate browser storage (engine settings, a game in progress against the engine and so on) because they are different
hostnames.

## Layout

```
app/
  main.py         app factory: routes, error mapping, headers, static files
  config.py       settings from environment / .env
  core/           pure chess logic (position keys, add-line rules), no web or DB imports
  db/             SQLAlchemy models, session, Alembic migrations
  repositories/   database queries (replaces the legacy DBFunctions.py)
  api/            FastAPI routers + request/response schemas
  tools/          command-line tools (legacy repertoire + games import, wild PGN import, combine a Chessable download)
  wild_fetch.py   background fetching of tournament games (Lichess broadcasts, TWIC)
  puzzle_import.py streaming import of the Lichess puzzle database
web/              frontend served as-is
  js/game.js      game state + rules wrapper (pure logic, unit tested)
  js/board.js     chessground wrapper + promotion picker
  js/movelist.js  move list rendering
  js/repertoire.js repertoire panel: pickers, explorer, lines, comments
  js/trainer.js   training session rules (pure logic, unit tested)
  js/training.js  training mode: board, auto replies, hints, results
  js/dashboard.js dashboard view: stats, lines with history, resets
  js/insights.js  dashboard insights: progress bars, forecast, activity, line sort/filter
  js/engine.js    Stockfish worker client + UCI parsing (helpers unit tested)
  js/analysis.js  engine panel, evaluation bar, engine arrows
  js/games.js     games list view + open-game panel (save, compare, PGN)
  js/wild.js      Wild tab: watched positions, spotted tournament games, fetch status
  js/masters.js   board Masters panel: masters moves and top games for the position
  js/speech-core.js hands-free: moves to speech, heard text to moves/commands (pure, unit tested)
  js/handsfree.js hands-free training: speech out/in, confirmations, typing, blindfold
  js/vosk-listener.js hands-free: offline recognition with Vosk (Firefox), chess words only
  js/puzzle.js    one puzzle's rules + rating chart path (pure logic, unit tested)
  js/puzzles.js   puzzle pages (in the Training tab) + puzzle mode on the board
  js/exercise.js  one course exercise's rules (pure logic, unit tested)
  js/courses.js   Training tab + course exercises on the board
  js/woodpecker.js  Woodpecker page in the Training tab
  js/endgame-core.js  endgame drills: random mates, reading the tablebase (pure logic, unit tested)
  js/endgames.js  endgame drills on the board + their page in the Training tab
  js/studies.js  endgame studies: their page in the Training tab (filters, favourites, import)
  js/practical.js  the Practical tab (engine in the browser); js/practical-core.js its scoring
  js/training-hub.js  the Training tab: hub, course pages, puzzle pages
  js/training-core.js  mini boards, drill levels, rating trend (pure logic, unit tested)
  js/dom.js       small DOM builders (mini boards, rings, breadcrumbs)
  js/woodpecker-core.js  Woodpecker times, pace and sorting (pure logic, unit tested)
  js/sounds.js    move sounds (Web Audio; choosing the sound is unit tested)
  js/play.js      play vs engine: levels, engine replies, takeback, resign, save
  js/api.js       JSON API client
  js/ui.js        dialogs, toast, local storage
  js/main.js      page wiring, keyboard, FEN tools
  vendor/         pinned third-party libraries (see below)
scripts/          one-off server scripts (database setup)
tests/            pytest (backend), tests/js (Node), tests/e2e (Playwright)
```

## Third-party code

| Library | Version | Licence | Location |
| --- | --- | --- | --- |
| chessground | 9.2.1 | GPL-3.0-or-later | `web/vendor/chessground/` |
| chess.js | 1.4.0 | BSD-2-Clause | `web/vendor/chess.js/` |
| Stockfish.js (Lite builds) | 19.0.1 | GPL-3.0 | `web/vendor/stockfish/` |
| @lichess-org/vosk-browser (Vosk WebAssembly) | 0.0.3 | Apache-2.0 | `web/vendor/vosk/` |
| Vosk model vosk-model-small-en-us-0.15 | 0.15 | Apache-2.0 | downloaded at image build (`scripts/fetch_voice_model.py`) |
| python-chess | 1.11.2 | GPL-3.0-or-later | `requirements.txt` |

The cburnett piece set and brown board theme ship with chessground. Because chessground and python-chess are GPL-3.0, keep this
repository private or license it under the GPL if you ever publish it.

To update a vendored library: `npm install <pkg>@<version>` in a scratch folder and copy the files listed above.
