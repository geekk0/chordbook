import { api } from '../api.js';
import { h } from '../dom.js';

export async function mount(root, { navigate }) {
  const status = h('p', { class: 'muted status', 'aria-live': 'polite' });
  const list = h('ul', { class: 'songs' });
  const name = h('input', {
    placeholder: 'New playlist, e.g. Friday gig',
    maxlength: '100',
    'aria-label': 'Playlist name',
  });
  const form = h(
    'form',
    {
      class: 'searchbar',
      onsubmit: async (event) => {
        event.preventDefault();
        if (!name.value.trim()) return;
        try {
          const created = await api.createPlaylist(name.value);
          navigate(`/playlist/${created.id}`);
        } catch (e) {
          if (e.status === 401) throw e;
          status.textContent = e.message;
        }
      },
    },
    name,
    h('button', { class: 'primary', type: 'submit', text: 'Create' }),
  );

  root.append(
    h(
      'main',
      { class: 'page' },
      h(
        'header',
        { class: 'topbar' },
        h('a', { href: '#/', class: 'icon', 'aria-label': 'Back to the library', text: '←' }),
        h('h1', { text: 'Playlists' }),
      ),
      form,
      status,
      list,
    ),
  );

  try {
    const playlists = await api.listPlaylists();
    list.replaceChildren(
      ...playlists.map((playlist) =>
        h(
          'li',
          {},
          h(
            'a',
            { href: `#/playlist/${playlist.id}`, class: 'row' },
            h('span', { class: 'title', text: playlist.name }),
            h('span', {
              class: 'artist',
              text: `${playlist.song_count} ${playlist.song_count === 1 ? 'song' : 'songs'}`,
            }),
          ),
        ),
      ),
    );
    if (!playlists.length) status.textContent = 'No playlists yet. Name one above to start.';
  } catch (e) {
    if (e.status === 401) throw e;
    status.textContent = e.message;
  }
}
