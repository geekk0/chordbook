import { api } from '../api.js';
import { h } from '../dom.js';

// New song: find on the chord sites, import by link or paste -> preview -> edit -> save. Existing song: edit directly.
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

  // Search: title (and artist) -> a list from the chord sites -> the chosen one is imported by link.
  const wantedTitle = h('input', { type: 'search', required: true, maxlength: '200', placeholder: 'Song title', 'aria-label': 'Song title to find' });
  const wantedArtist = h('input', { type: 'search', maxlength: '200', placeholder: 'Artist (optional)', 'aria-label': 'Artist to find' });
  const findButton = h('button', { class: 'primary', type: 'submit', text: 'Find chords' });
  const found = h('ul', { class: 'songs found' });
  const foundStatus = h('p', { class: 'muted', 'aria-live': 'polite' });
  const foundMore = h('div', { class: 'actions' });
  let picking = false;
  const pick = (song, note) => async () => {
    if (picking) return; // one page at a time
    picking = true;
    try {
      await run(note, 'Opening…', () => api.importUrl(song.url))();
      if (error.textContent) error.textContent = `${song.site}: ${error.textContent}. Try another version.`;
    } finally {
      picking = false;
    }
  };
  const find = async (everywhere) => {
    const [name, by] = [wantedTitle.value.trim(), wantedArtist.value.trim()];
    if (!name) return;
    error.textContent = '';
    found.replaceChildren();
    foundMore.replaceChildren();
    foundStatus.textContent = everywhere ? 'Asking every site…' : 'Searching…';
    findButton.disabled = true;
    try {
      const { songs, failed, complete } = await api.findSong(name, by, everywhere);
      found.replaceChildren(
        ...songs.map((song) => {
          const votes = song.votes ? ` · ★ ${song.rating} (${song.votes})` : '';
          const note = h('span', { class: 'artist', text: `${song.site}${votes}` });
          const row = h(
            'button',
            { type: 'button', class: 'row' },
            h('span', { class: 'title', text: song.artist ? `${song.title} — ${song.artist}` : song.title }),
            note,
          );
          row.addEventListener('click', pick(song, note));
          return h('li', {}, row);
        }),
      );
      const silent = failed.length ? ` No answer from ${failed.join(', ')}.` : '';
      foundStatus.textContent = (songs.length ? 'Choose a version to preview.' : 'Nothing found.') + silent;
      if (!complete) {
        foundMore.append(h('button', { type: 'button', text: 'Search other sites too', onclick: () => find(true) }));
      }
      if (complete) {
        // These do not answer the app, only a browser: find the song there and paste its link below.
        const words = `${name} ${by}`.trim();
        for (const [text, address] of [
          ['Open mychords ↗', `https://mychords.net/ru/search?q=${encodeURIComponent(words)}`],
          ['Open Google ↗', `https://www.google.com/search?q=${encodeURIComponent(`${words} chords`)}`],
        ]) {
          foundMore.append(h('a', { class: 'button', href: address, target: '_blank', rel: 'noopener noreferrer', text }));
        }
        foundMore.append(h('p', { class: 'muted', text: 'Found it there? Paste its link below.' }));
      }
    } catch (e) {
      foundStatus.textContent = '';
      if (e.status === 401) throw e;
      error.textContent = e.message;
    } finally {
      findButton.disabled = false;
    }
  };
  const findForm = h(
    'form',
    {
      class: 'find',
      onsubmit: (event) => {
        event.preventDefault();
        return find(false);
      },
    },
    wantedTitle,
    wantedArtist,
    findButton,
  );

  const source = h(
    'section',
    { class: 'card' },
    findForm,
    foundStatus,
    found,
    foundMore,
    h('p', { class: 'muted', text: 'or' }),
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
  else wantedTitle.focus();
}
