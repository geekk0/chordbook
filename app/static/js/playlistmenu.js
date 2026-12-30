// "Add to playlist" menu: a button that opens a small card listing the playlists (how many songs,
// a check where the song already is), with a way to start a new playlist on the spot. One menu
// serves every button that is made with trigger(), wherever the layout puts them.
import { api } from './api.js';
import { h } from './dom.js';
import { createPopover } from './popover.js';

export function playlistMenu({ songId, navigate }) {
  const popover = createPopover({ label: 'Add to playlist' });
  const pop = popover.el;
  let playlists = [];
  let status = '';
  let creating = false;

  async function addTo(playlist) {
    status = '';
    try {
      const updated = await api.addToPlaylist(playlist.id, songId);
      Object.assign(playlist, { contains_song: true, song_count: updated.songs.length });
      status = `Added to ${playlist.name}`;
    } catch (e) {
      if (e.status === 401) throw e;
      status = e.status === 409 ? 'Already in that playlist.' : e.message;
    }
    render();
  }

  async function createAndAdd(name) {
    status = '';
    try {
      const created = await api.createPlaylist(name);
      const updated = await api.addToPlaylist(created.id, songId);
      playlists.push({ id: created.id, name: created.name, song_count: updated.songs.length, contains_song: true });
      status = `Added to ${created.name}`;
      creating = false;
    } catch (e) {
      if (e.status === 401) throw e;
      status = e.message;
    }
    render();
  }

  function newPlaylistRow() {
    if (!creating) {
      return h('button', {
        type: 'button',
        class: 'menu-item menu-new',
        role: 'menuitem',
        text: '＋ New playlist…',
        onclick: () => {
          creating = true;
          render();
          pop.querySelector('input')?.focus();
        },
      });
    }
    const input = h('input', { placeholder: 'Playlist name', maxlength: '100', 'aria-label': 'New playlist name' });
    return h(
      'form',
      {
        class: 'menu-form',
        onsubmit: (event) => {
          event.preventDefault();
          if (input.value.trim()) createAndAdd(input.value);
        },
      },
      input,
      h('button', { type: 'submit', class: 'primary', text: 'Add' }),
    );
  }

  function render() {
    pop.replaceChildren(
      h('div', { class: 'menu-title', text: 'Add to playlist' }),
      h(
        'div',
        { class: 'menu-list', role: 'menu' },
        playlists.length
          ? playlists.map((playlist) =>
              h(
                'button',
                {
                  type: 'button',
                  class: `menu-item${playlist.contains_song ? ' in' : ''}`,
                  role: 'menuitem',
                  disabled: playlist.contains_song,
                  onclick: () => addTo(playlist),
                },
                h('span', { class: 'menu-mark', 'aria-hidden': 'true', text: playlist.contains_song ? '✓' : '' }),
                h('span', { class: 'menu-name', text: playlist.name }),
                h('span', { class: 'menu-count', text: String(playlist.song_count) }),
              ),
            )
          : h('p', { class: 'muted menu-empty', text: 'No playlists yet.' }),
      ),
      newPlaylistRow(),
      h(
        'p',
        { class: 'menu-status', role: 'status' },
        status,
        status.startsWith('Added') ? [' ', h('a', { href: '#/playlists', text: 'Open playlists' })] : null,
      ),
    );
    popover.place();
  }

  async function open(button) {
    status = '';
    creating = false;
    popover.open(button);
    pop.replaceChildren(h('p', { class: 'muted menu-empty', text: 'Loading…' }));
    popover.place();
    try {
      playlists = await api.listPlaylists(songId);
    } catch (e) {
      if (e.status === 401) throw e;
      playlists = [];
      status = e.message;
    }
    render();
    popover.items()[0]?.focus();
  }

  return {
    // A button that opens the menu; make as many as the layout needs.
    trigger(extraClass = '') {
      return h('button', {
        type: 'button',
        class: `menu-trigger ${extraClass}`.trim(),
        'aria-haspopup': 'dialog',
        'aria-expanded': 'false',
        text: '☰ ＋ Playlist',
        onclick: (event) =>
          popover.isOpen() && popover.anchor() === event.currentTarget ? popover.close() : open(event.currentTarget),
      });
    },
    destroy: () => popover.destroy(),
  };
}
