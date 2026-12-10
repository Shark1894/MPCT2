// Paused lines and repertoire conflicts: the dialogs shared by the board and the dashboard.

import { api } from './api.js';
import { describeConflicts } from './paused-core.js';
import { choiceDialog, plural, toast } from './ui.js';

/**
 * Resume lines, asking what to do if they clash with your live lines.
 * doResume({swap, force}) calls the API and returns {resumed, paused_others, conflicts}.
 * `what` names them in the message ("this branch"). Resolves to the final result, or null.
 */
export async function resumeWithChecks(doResume, what = 'these lines') {
  let r = await doResume({});
  if (r.resumed === 0 && r.conflicts.length) {
    const choice = await choiceDialog(
      'Two moves in the same position',
      `Resuming ${what} would give you two live moves here:\n\n${describeConflicts(r.conflicts)}\n\n` +
        'Swap pauses your other lines with the other move. Resume anyway keeps both (listed under Repertoire checks on the Dashboard).',
      [
        { label: 'Resume anyway', value: 'force' },
        { label: 'Swap', value: 'swap', kind: 'primary' },
      ],
    );
    if (!choice) return null;
    r = await doResume({ [choice]: true });
    if (r.resumed === 0) {
      toast('These lines give different moves among themselves, so Swap can’t choose for you. Resume anyway, then keep one move under Repertoire checks.', 'error');
      return null;
    }
  }
  if (r.resumed) {
    const others = r.paused_others ? `; paused ${plural(r.paused_others, 'other line')} in their place` : '';
    toast(`Resumed ${plural(r.resumed, 'line')}, due today${others}`);
  }
  if (r.resumed && r.conflicts.length) toast(`Still two moves in ${plural(r.conflicts.length, 'position')}: see Repertoire checks on the Dashboard.`, 'error');
  return r;
}

/**
 * After adding a line that gives a second move where your live lines already have one: offer to
 * keep the new move (pausing the lines with the other) or keep both. Resolves true if lines were paused.
 */
export async function settleAddedConflicts(res, repId, color) {
  const conflicts = res.conflicts ?? [];
  if (!conflicts.length) return false;
  const choice = await choiceDialog(
    'Two moves in the same position',
    `This line gives a second move where you already have one:\n\n${describeConflicts(conflicts)}\n\n` +
      'Use the new move pauses your lines with the other move (you can resume them later).',
    [
      { label: 'Keep both', value: 'both' },
      { label: 'Use the new move', value: 'new', kind: 'primary' },
    ],
  );
  if (choice !== 'new') return false;
  let paused = 0;
  for (const c of conflicts) {
    const mine = c.moves.find((m) => m.line_ids.includes(res.line_id));
    if (mine) paused += (await api.keepMove(repId, color, c.position_id, mine.uci)).paused;
  }
  toast(`Paused ${plural(paused, 'line')} with the other move`);
  return paused > 0;
}
