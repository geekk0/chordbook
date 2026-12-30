import { api, clearToken } from '../api.js';
import { h } from '../dom.js';
import { load, save } from '../storage.js';
import { preloadSamples } from '../samples.js';
import { themeMenu } from '../thememenu.js';
import { createEarlyPicker, isConfident, search } from '../search.js';
import { listen, voiceSupported } from '../voice.js';

const LANG_KEY = 'chordbook.voiceLang';
const LANGS = { 'en-US': 'EN', 'ru-RU': 'RU' };
// What the speech recogniser's error codes mean for the user. Recognition is done by the browser and
// most of them need a connection; searching by typing works offline.
const VOICE_ERRORS = {
  'no-speech': 'Heard nothing.',
  network: 'Voice search needs an internet connection in this browser. Type to search instead.',
  'not-allowed': 'The microphone is blocked for this site. Allow it in the browser settings.',
  'service-not-allowed': 'Voice recognition is not allowed here. Check the browser and system settings.',
  'audio-capture': 'No microphone found.',
};

export async function mount(root, { navigate }) {
  const input = h('input', {
    type: 'search',
    placeholder: 'Search title or artist',
    autocomplete: 'off',
    enterkeyhint: 'search',
    'aria-label': 'Search',
  });
  const status = h('p', { class: 'muted status', 'aria-live': 'polite' });
  const themes = themeMenu();
  const list = h('ul', { class: 'songs' });
  const controls = h('div', { class: 'searchbar' }, input);
  let songs = [];

  const render = () => {
    const results = search(songs, input.value);
    list.replaceChildren(
      ...results.map(({ song }) =>
        h(
          'li',
          {},
          h(
            'a',
            { href: `#/song/${song.id}`, class: 'row' },
            h('span', { class: 'title', text: song.title }),
            h('span', { class: 'artist', text: song.artist }),
          ),
        ),
      ),
    );
    if (!songs.length) status.textContent = 'No songs yet. Import one with the + button.';
    else if (!results.length) status.textContent = 'Nothing found.';
    else if (!status.dataset.voice) status.textContent = '';
    delete status.dataset.voice;
  };
  input.addEventListener('input', render);

  // Opens every song once (and its original key) so the whole library is readable offline.
  // Other keys are saved as you visit songs. Sequential: it is a lot of small requests.
  const saveButton = h('button', {
    type: 'button',
    class: 'icon',
    'aria-label': 'Save all songs for offline use',
    text: '⤓',
    onclick: async () => {
      if (!navigator.onLine) {
        status.textContent = 'Go online to save songs for offline use.';
        return;
      }
      saveButton.disabled = true;
      let done = 0;
      try {
        for (const { id } of songs) {
          const song = await api.getSong(id);
          await api.transpose(song.content, 0, 'sharps');
          status.textContent = `Saving for offline… ${++done}/${songs.length}`;
        }
        const playlists = await api.listPlaylists();
        for (const playlist of playlists) await api.getPlaylist(playlist.id);
        await preloadSamples();
        status.textContent = `Saved ${songs.length} songs, ${playlists.length} playlists and the guitar sounds for offline use.`;
      } catch (e) {
        if (e.status === 401) {
          clearToken();
          navigate('/login');
        } else {
          status.textContent = `Stopped after ${done}/${songs.length}: ${e.message}`;
        }
      } finally {
        saveButton.disabled = false;
      }
    },
  });

  if (voiceSupported()) {
    let lang = load(LANG_KEY, 'en-US');
    const langButton = h('button', {
      type: 'button',
      class: 'chip',
      'aria-label': 'Voice language',
      text: LANGS[lang],
      onclick: () => {
        lang = lang === 'en-US' ? 'ru-RU' : 'en-US';
        save(LANG_KEY, lang);
        langButton.textContent = LANGS[lang];
      },
    });
    const mic = h('button', {
      type: 'button',
      class: 'icon',
      'aria-label': 'Voice search',
      text: '🎤',
      onclick: () => {
        mic.classList.add('active');
        status.textContent = 'Listening…';
        const started = performance.now();
        const seconds = () => `${((performance.now() - started) / 1000).toFixed(1)} s`;
        const pickEarly = createEarlyPicker(songs);
        let finished = false;
        const finish = (song, text, note) => {
          finished = true;
          input.value = text;
          status.dataset.voice = '1';
          status.textContent = `Heard: “${text}” · ${note} ${seconds()}`;
          console.info(`[voice] ${note} ${seconds()}: “${text}” -> ${song ? song.title : 'no song'}`);
          render();
          if (song) navigate(`/song/${song.id}`);
        };
        const listening = listen(lang, {
          // Without waiting for the end of the phrase: show it as it comes, and open the song as
          // soon as it is clearly the one.
          onInterim: (partial) => {
            if (finished) return;
            input.value = partial;
            status.textContent = `Heard: “${partial}”…`;
            render();
            const song = pickEarly(partial);
            if (song) {
              listening.abort();
              finish(song, partial, 'opened early at');
            }
          },
          onResult: (alternatives) => {
            if (finished) return;
            // Take the alternative that matches the library best.
            const best = alternatives
              .map((text) => ({ text, results: search(songs, text) }))
              .sort((a, b) => (b.results[0]?.score ?? 0) - (a.results[0]?.score ?? 0))[0];
            finish(isConfident(best.results) ? best.results[0].song : null, best.text, 'final at');
          },
          onError: (code) => {
            if (finished || code === 'aborted') return;
            status.textContent = VOICE_ERRORS[code] ?? `Voice error: ${code}`;
          },
          onEnd: () => mic.classList.remove('active'),
        });
      },
    });
    controls.append(langButton, mic);
  }

  root.append(
    h(
      'main',
      { class: 'page' },
      h(
        'header',
        { class: 'topbar' },
        h('h1', { text: 'chordbook' }),
        h(
          'div',
          { class: 'songs-tools' },
          themes.trigger(),
          saveButton,
          h('a', { href: '#/tuner', class: 'icon', 'aria-label': 'Guitar tuner', text: '🎸' }),
          h('a', { href: '#/playlists', class: 'icon', 'aria-label': 'Playlists', text: '☰' }),
          h('a', { href: '#/new', class: 'icon', 'aria-label': 'Import a song', text: '＋' }),
        ),
      ),
      controls,
      status,
      list,
    ),
  );

  try {
    songs = await api.listSongs();
    render();
  } catch (e) {
    if (e.status !== 401) status.textContent = e.message;
    else throw e;
  }
  return () => themes.destroy(); // the menu card lives on <body>: remove it with the page
}
