import { load, remove, save } from './storage.js';

const TOKEN_KEY = 'chordbook.token';

export const getToken = () => load(TOKEN_KEY, '');
export const setToken = (token) => save(TOKEN_KEY, token);
export const clearToken = () => {
  remove(TOKEN_KEY);
  // Cached songs belong to the signed-in user: let the service worker drop them.
  navigator.serviceWorker?.controller?.postMessage({ type: 'clear-api' });
};

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function call(method, path, body) {
  const headers = { Authorization: `Bearer ${getToken()}` };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  let response;
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, 'Server is unreachable');
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    const message = typeof detail === 'string' ? detail : `Request failed (${response.status})`;
    throw new ApiError(response.status, message);
  }
  return data;
}

export const api = {
  listSongs: () => call('GET', '/api/songs?limit=500'),
  getSong: (id) => call('GET', `/api/songs/${id}`),
  createSong: (song) => call('POST', '/api/songs', song),
  updateSong: (id, patch) => call('PATCH', `/api/songs/${id}`, patch),
  deleteSong: (id) => call('DELETE', `/api/songs/${id}`),
  transpose: (text, steps, spelling) => call('POST', '/api/transpose', { text, steps, spelling }),
  importUrl: (url) => call('POST', '/api/import', { url }),
  // Looks for a song on the chord sites; `everywhere` asks all of them, not just the first.
  findSong: (title, artist, everywhere = false) =>
    call('POST', '/api/import/search', { title, artist, everywhere }),
  importText: (text) => call('POST', '/api/import/text', { text }),
  // Batch import: classify links (and mark those already saved) without fetching anything.
  planLinks: (urls) => call('POST', '/api/import/plan', { urls }),
  planBookmarks: (html) => call('POST', '/api/import/bookmarks', { html }),
  // With a song id each playlist also says whether it already holds that song.
  listPlaylists: (songId) => call('GET', songId ? `/api/playlists?song_id=${songId}` : '/api/playlists'),
  getPlaylist: (id) => call('GET', `/api/playlists/${id}`),
  createPlaylist: (name) => call('POST', '/api/playlists', { name }),
  renamePlaylist: (id, name) => call('PATCH', `/api/playlists/${id}`, { name }),
  deletePlaylist: (id) => call('DELETE', `/api/playlists/${id}`),
  // Replaces the songs and their order in one step (add, remove and reorder).
  setPlaylistSongs: (id, songIds) => call('PUT', `/api/playlists/${id}/songs`, { song_ids: songIds }),
  addToPlaylist: (id, songId) => call('POST', `/api/playlists/${id}/songs`, { song_id: songId }),
};
