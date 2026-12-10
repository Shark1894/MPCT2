// Small shared UI helpers: modal form/confirm dialogs, a toast, and safe localStorage.

let dialogEl;

function getDialog() {
  if (!dialogEl) {
    dialogEl = document.createElement('dialog');
    dialogEl.className = 'modal';
    document.body.appendChild(dialogEl);
  }
  return dialogEl;
}

/**
 * Show a modal form. fields: [{ name, label, type, value, options, required, placeholder, file }]
 *   type: 'text' (default), 'select' (options: [[value, label]]), 'date', 'textarea', 'checkbox'
 *   required: text fields are required unless required: false
 *   file: for a textarea, an accept string (e.g. '.pgn') adds a "Choose file" button that loads a file into it
 *   multiple: with file, several files can be chosen; their texts are loaded one after another
 * Resolves to { name: value, ... } (checkboxes give true/false) or null if cancelled.
 */
export function formDialog({ title, message = '', fields = [], submit = 'Save', danger = false }) {
  const dlg = getDialog();
  dlg.innerHTML = '';
  const form = document.createElement('form');
  form.method = 'dialog';

  const h = document.createElement('h2');
  h.textContent = title;
  form.appendChild(h);

  if (message) {
    const p = document.createElement('p');
    p.className = 'modal-message';
    p.textContent = message;
    form.appendChild(p);
  }

  for (const f of fields) {
    const label = document.createElement('label');
    label.className = f.type === 'checkbox' ? 'modal-field modal-check' : 'modal-field';
    const span = document.createElement('span');
    span.textContent = f.label;
    let input;
    if (f.type === 'select') {
      input = document.createElement('select');
      for (const [value, text] of f.options) input.appendChild(new Option(text, value));
    } else if (f.type === 'textarea') {
      input = document.createElement('textarea');
      input.rows = 8;
      input.spellcheck = false;
    } else {
      input = document.createElement('input');
      input.type = f.type === 'date' || f.type === 'checkbox' ? f.type : 'text';
      if (input.type === 'text') input.maxLength = f.maxLength ?? 100;
      input.autocomplete = 'off';
    }
    input.name = f.name;
    if (f.placeholder) input.placeholder = f.placeholder;
    if ((f.type ?? 'text') === 'text' && f.required !== false) input.required = true;
    if (f.type === 'textarea' && f.required) input.required = true;
    if (f.type === 'checkbox') input.checked = Boolean(f.value);
    else if (f.value !== undefined && f.value !== null) input.value = f.value;

    if (f.type === 'checkbox') label.append(input, span);
    else label.append(span, input);

    if (f.type === 'textarea' && f.file) {
      const picker = document.createElement('input');
      picker.type = 'file';
      picker.accept = f.file;
      picker.multiple = Boolean(f.multiple);
      picker.hidden = true;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'small';
      btn.textContent = f.multiple ? 'Choose files…' : 'Choose file…';
      btn.addEventListener('click', () => picker.click());
      const chosen = document.createElement('span');
      chosen.className = 'modal-files meta';
      chosen.hidden = true;
      picker.addEventListener('change', async () => {
        const files = [...picker.files];
        if (!files.length) return;
        const texts = await Promise.all(files.map((file) => file.text()));
        input.value = texts.map((t) => t.trim()).filter(Boolean).join('\n\n');
        chosen.hidden = files.length < 2;
        chosen.textContent = `${files.length} files: ${files.map((file) => file.name).join(', ')}`;
      });
      label.append(btn, chosen, picker);
    }
    form.appendChild(label);
  }

  const actions = document.createElement('div');
  actions.className = 'modal-actions';
  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.textContent = 'Cancel';
  const ok = document.createElement('button');
  ok.type = 'submit';
  ok.textContent = submit;
  ok.className = danger ? 'danger' : 'primary';
  actions.append(cancel, ok);
  form.appendChild(actions);
  dlg.appendChild(form);

  return new Promise((resolve) => {
    let result = null;
    cancel.addEventListener('click', () => dlg.close());
    form.addEventListener('submit', () => {
      result = {};
      for (const f of fields) {
        const el = form.elements.namedItem(f.name);
        result[f.name] = f.type === 'checkbox' ? el.checked : String(el.value).trim();
      }
    });
    dlg.addEventListener('close', () => resolve(result), { once: true });
    dlg.showModal();
    (form.querySelector('input:not([type=file]), select, textarea') ?? ok).focus();
  });
}

/** Show a read-only modal: a title, some nodes and a Close button. Resolves when closed. */
export function infoDialog(title, nodes = []) {
  const dlg = getDialog();
  dlg.innerHTML = '';
  const form = document.createElement('form');
  form.method = 'dialog';
  form.className = 'modal-info';
  const h = document.createElement('h2');
  h.textContent = title;
  const actions = document.createElement('div');
  actions.className = 'modal-actions';
  const close = document.createElement('button');
  close.type = 'submit';
  close.className = 'primary';
  close.textContent = 'Close';
  actions.appendChild(close);
  form.append(h, ...nodes, actions);
  dlg.appendChild(form);
  return new Promise((resolve) => {
    dlg.addEventListener('close', () => resolve(), { once: true });
    dlg.showModal();
    close.focus();
  });
}

/**
 * A modal with several buttons. choices: [{ label, value, kind: 'primary' | 'danger' | '' }],
 * shown after Cancel in the order given. Resolves to the chosen value, or null if cancelled.
 */
export function choiceDialog(title, message, choices) {
  const dlg = getDialog();
  dlg.innerHTML = '';
  const form = document.createElement('form');
  form.method = 'dialog';
  const h = document.createElement('h2');
  h.textContent = title;
  const p = document.createElement('p');
  p.className = 'modal-message';
  p.textContent = message;
  const actions = document.createElement('div');
  actions.className = 'modal-actions';
  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.textContent = 'Cancel';
  actions.appendChild(cancel);
  let result = null;
  const buttons = choices.map((c) => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.textContent = c.label;
    if (c.kind) btn.className = c.kind;
    btn.addEventListener('click', () => {
      result = c.value;
      dlg.close();
    });
    actions.appendChild(btn);
    return btn;
  });
  cancel.addEventListener('click', () => dlg.close());
  form.append(h, p, actions);
  dlg.appendChild(form);
  return new Promise((resolve) => {
    dlg.addEventListener('close', () => resolve(result), { once: true });
    dlg.showModal();
    (buttons.find((b) => b.classList.contains('primary')) ?? cancel).focus();
  });
}

export async function confirmDialog(title, message, confirmLabel = 'Delete') {
  return (await formDialog({ title, message, submit: confirmLabel, danger: true })) !== null;
}

export function isModalOpen() {
  return Boolean(dialogEl?.open);
}

// ---- opening picker -----------------------------------------------------------

/** Fill a <select> with openings grouped under "White" and "Black" headings, A to Z within each. */
export function fillOpeningSelect(select, openings) {
  select.innerHTML = '';
  for (const [color, label] of [
    ['white', 'White'],
    ['black', 'Black'],
  ]) {
    const group = openings.filter((o) => o.color === color).sort((a, b) => a.name.localeCompare(b.name));
    if (group.length === 0) continue;
    const optgroup = document.createElement('optgroup');
    optgroup.label = label;
    for (const o of group) optgroup.appendChild(new Option(o.name, o.id));
    select.appendChild(optgroup);
  }
}

// ---- dates ----------------------------------------------------------------

function localIsoToday() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** Whole days from today (local) to an ISO date (YYYY-MM-DD); negative = in the past. */
export function daysFromToday(isoDate) {
  return Math.round((Date.parse(isoDate) - Date.parse(localIsoToday())) / 864e5);
}

/** 'Today', 'Tomorrow', 'In 5 days', 'Overdue 2 days' for a review date. */
export function describeDue(isoDate) {
  const days = daysFromToday(isoDate);
  if (days < 0) return `Overdue ${-days} day${days === -1 ? '' : 's'}`;
  if (days === 0) return 'Today';
  if (days === 1) return 'Tomorrow';
  return `In ${days} days`;
}

export function plural(n, word) {
  return `${n} ${word}${n === 1 ? '' : 's'}`;
}

// ---- toast ----------------------------------------------------------------

let toastTimer;

export function toast(text, kind = '') {
  let el = document.getElementById('toast');
  if (!el) {
    el = document.createElement('div');
    el.id = 'toast';
    el.setAttribute('role', 'status');
    el.setAttribute('aria-live', 'polite');
    document.body.appendChild(el);
  }
  el.textContent = text;
  el.className = `toast show ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('show'), kind === 'error' ? 5000 : 2500);
}

// ---- storage (per browser; may be unavailable) -----------------------------

export const store = {
  get(key, fallback = null) {
    try {
      const raw = localStorage.getItem(`mpct.${key}`);
      return raw === null ? fallback : JSON.parse(raw);
    } catch {
      return fallback;
    }
  },
  set(key, value) {
    try {
      localStorage.setItem(`mpct.${key}`, JSON.stringify(value));
    } catch {
      /* storage blocked or full: not important */
    }
  },
};

/**
 * Branch tags as a tree: each under the deepest branch its main line passes through
 * (`parent_id` from the server), keeping the given order among siblings. [{tag, depth}].
 */
export function tagTree(tags) {
  const ids = new Set(tags.map((t) => t.id));
  const kids = new Map();
  for (const t of tags) {
    const p = t.parent_id != null && ids.has(t.parent_id) ? t.parent_id : null;
    if (!kids.has(p)) kids.set(p, []);
    kids.get(p).push(t);
  }
  const out = [];
  const walk = (parent, depth) => {
    for (const t of kids.get(parent) ?? []) {
      out.push({ tag: t, depth });
      walk(t.id, depth + 1);
    }
  };
  walk(null, 0);
  return out;
}

/**
 * Fill a branch picker: "All lines", then the branches nested under the ones they belong to.
 * `label(t)` names a branch. With `rest`, a branch with sub-branches also offers its other lines
 * (those in none of them), as value -id.
 */
export function fillTagSelect(sel, tags, { label = (t) => `${t.name} (${t.lines})`, rest = false, all = 'All lines' } = {}) {
  sel.innerHTML = '';
  if (all) sel.appendChild(new Option(all, ''));
  const pad = (depth) => (depth ? `${'\u00a0\u00a0\u00a0'.repeat(depth - 1)}\u00a0└\u00a0` : '');
  for (const { tag, depth } of tagTree(tags)) {
    sel.appendChild(new Option(`${pad(depth)}${label(tag)}`, String(tag.id)));
    if (rest && tag.rest_lines != null) {
      sel.appendChild(new Option(`${pad(depth + 1)}Other ${tag.name} lines (${tag.rest_lines})`, String(-tag.id)));
    }
  }
}

/**
 * A tag filter's branch: the tag, or for -id (a branch's other lines, in none of its sub-branches)
 * the branch with those counts. null when gone.
 */
export function tagFilterOf(tags, tagId) {
  if (tagId == null) return null;
  if (tagId > 0) return tags.find((t) => t.id === tagId) ?? null;
  const t = tags.find((x) => x.id === -tagId);
  if (!t || t.rest_lines == null) return null;
  return { ...t, id: tagId, branchId: t.id, name: `${t.name} (other lines)`, lines: t.rest_lines, due: t.rest_due, rest: true };
}
