import { api } from '../api.js';
import { h } from '../dom.js';
import { search } from '../search.js';

// One playlist: its songs in order (move, remove), and the library to add from.
export async function mount(root, { params, navigate }) {
  const id = Number(params[0]);
  let playlist = await api.getPlaylist(id);
  const library = await api.listSongs();

  const error = h('p', { class: 'error', role: 'alert' });
  const title = h('h1');
  const rows = h('ol', { class: 'songs playlist-songs' });
  const picker = h('ul', { class: 'songs' });
  const query = h('input', {
    type: 'search',
    placeholder: 'Add a song: search the library',
    autocomplete: 'off',
    'aria-label': 'Search the library',
  });
  const playButton = h('a', { class: 'button primary play-all', text: '▶ Play' });

  const ids = () => playlist.songs.map((song) => song.id);
  const link = (songId) => `#/song/${songId}?pl=${id}`;

  async function change(request) {
    error.textContent = '';
    try {
      playlist = await request();
      render();
    } catch (e) {
      if (e.status === 401) throw e;
      error.textContent = e.message;
    }
  }
  const move = (index, delta) => {
    const next = ids();
    const target = index + delta;
    if (target < 0 || target >= next.length) return;
    [next[index], next[target]] = [next[target], next[index]];
    return change(() => api.setPlaylistSongs(id, next));
  };
  const remove = (index) => change(() => api.setPlaylistSongs(id, ids().filter((_, i) => i !== index)));
  const add = (songId) => change(() => api.addToPlaylist(id, songId));

  const small = (label, text, onclick, disabled = false) =>
    h('button', { type: 'button', class: 'icon small', 'aria-label': label, text, onclick, disabled });

  function render() {
    title.textContent = playlist.name;
    document.title = `${playlist.name} - chordbook`;
    const count = playlist.songs.length;
    rows.replaceChildren(
      ...playlist.songs.map((song, index) =>
        h(
          'li',
          { class: 'playlist-row' },
          h('span', { class: 'number', text: String(index + 1) }),
          h(
            'a',
            { href: link(song.id), class: 'row' },
            h('span', { class: 'title', text: song.title }),
            h('span', { class: 'artist', text: song.artist }),
          ),
          small(`Move ${song.title} up`, '▲', () => move(index, -1), index === 0),
          small(`Move ${song.title} down`, '▼', () => move(index, 1), index === count - 1),
          small(`Remove ${song.title}`, '✕', () => remove(index)),
        ),
      ),
    );
    if (!count) rows.append(h('li', { class: 'muted status', text: 'Empty. Add songs below.' }));
    if (count) playButton.setAttribute('href', link(playlist.songs[0].id));
    playButton.hidden = !count;
    renderPicker();
  }

  function renderPicker() {
    const inside = new Set(ids());
    const candidates = library.filter((song) => !inside.has(song.id));
    const results = search(candidates, query.value).slice(0, 30);
    picker.replaceChildren(
      ...results.map(({ song }) =>
        h(
          'li',
          { class: 'playlist-row' },
          h(
            'span',
            { class: 'row static' },
            h('span', { class: 'title', text: song.title }),
            h('span', { class: 'artist', text: song.artist }),
          ),
          small(`Add ${song.title}`, '＋', () => add(song.id)),
        ),
      ),
    );
  }
  query.addEventListener('input', renderPicker);

  const rename = () => {
    const input = h('input', { value: playlist.name, maxlength: '100', 'aria-label': 'Playlist name' });
    const form = h(
      'form',
      {
        class: 'rename',
        onsubmit: async (event) => {
          event.preventDefault();
          if (!input.value.trim()) return;
          await change(() => api.renamePlaylist(id, input.value));
          form.replaceWith(title);
        },
      },
      input,
      h('button', { class: 'primary', type: 'submit', text: 'Save' }),
    );
    title.replaceWith(form);
    input.focus();
  };
  const destroy = async () => {
    if (!confirm(`Delete the playlist “${playlist.name}”? The songs stay in the library.`)) return;
    try {
      await api.deletePlaylist(id);
      navigate('/playlists');
    } catch (e) {
      if (e.status === 401) throw e;
      error.textContent = e.message;
    }
  };

  root.append(
    h(
      'main',
      { class: 'page' },
      h(
        'header',
        { class: 'topbar' },
        h('a', { href: '#/playlists', class: 'icon', 'aria-label': 'Back to playlists', text: '←' }),
        title,
        h('button', { class: 'icon', type: 'button', 'aria-label': 'Rename', text: '✎', onclick: rename }),
        h('button', { class: 'icon', type: 'button', 'aria-label': 'Delete playlist', text: '🗑', onclick: destroy }),
      ),
      error,
      h('div', { class: 'searchbar' }, playButton),
      rows,
      h('h2', { class: 'section-title', text: 'Add songs' }),
      h('div', { class: 'searchbar' }, query),
      picker,
    ),
  );
  render();
}
