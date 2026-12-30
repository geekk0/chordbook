import { api } from '../api.js';
import { h } from '../dom.js';

// New song: import by link or paste -> preview -> edit -> save. Existing song: edit directly.
export async function mount(root, { params, navigate }) {
  const editingId = params[0] ? Number(params[0]) : null;
  const state = { title: '', artist: '', content: '', capo: 0, sourceUrl: '' };
  if (editingId) Object.assign(state, await api.getSong(editingId));

  const error = h('p', { class: 'error', role: 'alert' });
  const busy = (button, label, on) => {
    button.disabled = on;
    button.dataset.label ??= button.textContent;
    button.textContent = on ? label : button.dataset.label;
  };

  const title = h('input', { required: true, maxlength: '200', placeholder: 'Title' });
  const artist = h('input', { maxlength: '200', placeholder: 'Artist' });
  const capo = h(
    'select',
    { 'aria-label': 'Capo' },
    ...Array.from({ length: 13 }, (_, n) =>
      h('option', { value: String(n), text: n ? `Capo ${n}` : 'No capo' }),
    ),
  );
  const content = h('textarea', {
    class: 'sheet-input',
    rows: '18',
    spellcheck: 'false',
    maxlength: '50000',
    required: true,
    placeholder: 'Chords above lyrics',
  });
  const form = h(
    'form',
    {
      class: 'editor',
      onsubmit: async (event) => {
        event.preventDefault();
        const body = {
          title: title.value.trim(),
          artist: artist.value.trim(),
          content: content.value,
          capo: Number(capo.value),
        };
        try {
          const saved = editingId
            ? await api.updateSong(editingId, body)
            : await api.createSong({ ...body, source_urls: state.sourceUrl ? [state.sourceUrl] : [] });
          navigate(`/song/${saved.id}`);
        } catch (e) {
          if (e.status === 401) throw e;
          error.textContent = e.message;
        }
      },
    },
    title,
    artist,
    capo,
    content,
    h(
      'div',
      { class: 'actions' },
      h('a', { href: editingId ? `#/song/${editingId}` : '#/', class: 'button', text: 'Cancel' }),
      h('button', { class: 'primary', type: 'submit', text: 'Save' }),
    ),
    editingId &&
      h('button', {
        class: 'danger',
        type: 'button',
        text: 'Delete song',
        onclick: async () => {
          if (!confirm(`Delete “${state.title}”?`)) return;
          try {
            await api.deleteSong(editingId);
            navigate('/');
          } catch (e) {
            if (e.status === 401) throw e;
            error.textContent = e.message;
          }
        },
      }),
  );
  const fill = () => {
    title.value = state.title;
    artist.value = state.artist;
    capo.value = String(state.capo);
    content.value = state.content;
    form.hidden = false;
    source.hidden = true;
    title.focus();
  };

  const url = h('input', { type: 'url', placeholder: 'https://… link to a chord page' });
  const paste = h('textarea', { rows: '6', placeholder: 'Or paste the chords here', maxlength: '50000' });
  const importButton = h('button', { class: 'primary', type: 'button', text: 'Import link' });
  const pasteButton = h('button', { type: 'button', text: 'Use pasted text' });
  const run = (button, label, action) => async () => {
    error.textContent = '';
    busy(button, label, true);
    try {
      const preview = await action();
      Object.assign(state, {
        title: preview.title,
        artist: preview.artist,
        content: preview.content,
        sourceUrl: preview.source_url,
      });
      fill();
    } catch (e) {
      if (e.status === 401) throw e;
      error.textContent = e.message;
    } finally {
      busy(button, label, false);
    }
  };
  importButton.addEventListener(
    'click',
    run(importButton, 'Importing…', () => api.importUrl(url.value.trim())),
  );
  pasteButton.addEventListener(
    'click',
    run(pasteButton, 'Working…', () => api.importText(paste.value)),
  );
  const source = h(
    'section',
    { class: 'card' },
    url,
    importButton,
    h('p', { class: 'muted', text: 'or' }),
    paste,
    pasteButton,
    h('p', { class: 'muted' }, 'Many songs? ', h('a', { href: '#/import', text: 'Import several links or a bookmarks file' })),
  );

  root.append(
    h(
      'main',
      { class: 'page' },
      h(
        'header',
        { class: 'topbar' },
        h('a', { href: editingId ? `#/song/${editingId}` : '#/', class: 'icon', 'aria-label': 'Back', text: '←' }),
        h('h1', { text: editingId ? 'Edit song' : 'New song' }),
      ),
      error,
      source,
      form,
    ),
  );
  form.hidden = true;
  if (editingId) fill();
  else url.focus();
}
