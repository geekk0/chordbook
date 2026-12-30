import { api } from '../api.js';
import { strum } from '../audio.js';
import { Autoscroller } from '../autoscroll.js';
import { hideChord, showChord } from '../chordpop.js';
import { playlistMenu } from '../playlistmenu.js';
import { preloadSamples } from '../samples.js';
import { themeMenu } from '../thememenu.js';
import { debounce, h } from '../dom.js';
import { load, save } from '../storage.js';

const FONT_KEY = 'chordbook.fontSize';
const SPELLING_KEY = 'chordbook.spelling';
const SOUND_KEY = 'chordbook.sound';
const LAST_SPEED_KEY = 'chordbook.lastSpeed';
const MIN_SPEED = 5;
const MAX_SPEED = 150;
const DEFAULT_SPEED = 25;
const clampSpeed = (value) =>
  Math.min(MAX_SPEED, Math.max(MIN_SPEED, Number(value) || DEFAULT_SPEED));
// sharps = like Ultimate Guitar, flats, auto = by the key signature of the new key
const SPELLINGS = [
  ['sharps', '♯'],
  ['flats', '♭'],
  ['auto', 'Auto'],
];
const MIN_FONT = 11;
const MAX_FONT = 28;
const SECTION_RE = /^\s*(\[[^\]]+\]|==.+==|--\s*.+\s*--)\s*$/;
const mod12 = (n) => ((n % 12) + 12) % 12;

// Default text size: on a phone 17px; on a wide screen the sheet is a centred column of two thirds
// of the width, so pick the largest size at which ~70 monospace columns (0.6em each) still fit without scrolling.
function defaultFontSize() {
  if (innerWidth < 900) return 17;
  const padding = Math.min(32, Math.max(16, innerWidth * 0.02)); // keep in sync with --sheet-pad
  const fit = Math.floor(((innerWidth * 2) / 3 - 2 * padding) / (70 * 0.6));
  return Math.min(26, Math.max(16, fit));
}

export async function mount(root, { params, query, navigate }) {
  const id = Number(params[0]);
  const song = await api.getSong(id);
  // Opened from a playlist (#/song/5?pl=2): its songs, in order, go to the side widget.
  const playlistId = Number(query?.get('pl')) || null;
  let playlist = null;
  if (playlistId) {
    try {
      playlist = await api.getPlaylist(playlistId);
    } catch (e) {
      if (e.status === 401) throw e; // a missing or unreachable playlist: just read the song
    }
  }
  const prefsKey = `chordbook.song.${id}`;
  // What the song itself remembers: only what was changed in it. Anything else is inherited, so a
  // song never opened at a speed of its own starts at the speed last played, not at a fixed one.
  const own = load(prefsKey, {});
  const prefs = {
    transpose: own.transpose ?? 0,
    speed: clampSpeed(own.speed ?? load(LAST_SPEED_KEY, DEFAULT_SPEED)),
  };
  const remember = (field, value) => {
    prefs[field] = value;
    own[field] = value; // saved for this song only when it was changed here
    save(prefsKey, own);
  };
  let capo = song.capo;
  let font = load(FONT_KEY, defaultFontSize());
  let sound = load(SOUND_KEY, true);
  let shapes = {};
  let spelling = load(SPELLING_KEY, 'sharps');
  if (!SPELLINGS.some(([name]) => name === spelling)) spelling = 'sharps';
  const cache = new Map();

  const sheet = h('pre', { class: 'sheet', tabindex: '0' });
  const error = h('p', { class: 'error', role: 'alert' });
  const keyLabel = h('output', { class: 'value wide' });
  const capoLabel = h('output', { class: 'value wide' });
  const speedLabel = h('output', { class: 'value' });
  const spellingButton = h('button', {
    type: 'button',
    class: 'chip',
    'aria-label': 'Sharps or flats',
    onclick: () => {
      const next = SPELLINGS[(SPELLINGS.findIndex(([name]) => name === spelling) + 1) % SPELLINGS.length];
      spelling = next[0];
      save(SPELLING_KEY, spelling);
      render().then(prefetch);
    },
  });
  const soundButton = h('button', {
    type: 'button',
    class: 'chip',
    'aria-label': 'Chord sound on/off',
    onclick: () => {
      sound = !sound;
      save(SOUND_KEY, sound);
      syncLabels();
    },
  });
  const playButton = h('button', { class: 'primary play', type: 'button' });
  const speed = h('input', {
    type: 'range',
    min: String(MIN_SPEED),
    max: String(MAX_SPEED),
    step: '5',
    value: String(prefs.speed),
    'aria-label': 'Scroll speed',
  });

  const scroller = new Autoscroller({
    onChange: () => {
      syncPlay();
      if (scroller.running) save(LAST_SPEED_KEY, scroller.speed);
    },
  });
  scroller.speed = prefs.speed;

  const syncPlay = () => {
    playButton.textContent = scroller.running ? '❚❚ Pause' : '▶ Scroll';
    playButton.classList.toggle('active', scroller.running);
  };
  const syncLabels = () => {
    keyLabel.textContent = `Key ${prefs.transpose > 0 ? '+' : ''}${prefs.transpose}`;
    capoLabel.textContent = capo ? `Capo ${capo}` : 'No capo';
    speedLabel.textContent = `${prefs.speed}`;
    soundButton.textContent = sound ? '🔊' : '🔇';
    spellingButton.textContent = SPELLINGS.find(([name]) => name === spelling)[1];
    document.documentElement.style.setProperty('--sheet-size', `${font}px`);
  };

  // Answers are cached per (spelling, steps) in memory and, through the service worker, on the
  // device. Spelling is irrelevant at 0 steps, so those requests share one key (and one offline copy).
  async function loadTransposed(steps) {
    const effective = steps === 0 ? 'sharps' : spelling;
    const key = `${effective}:${steps}`;
    if (!cache.has(key)) cache.set(key, await api.transpose(song.content, steps, effective));
    return cache.get(key);
  }

  let alive = true;
  let prefetchRun = 0;
  // Warm the other keys in the background: key changes become instant and stay readable offline.
  async function prefetch() {
    const run = ++prefetchRun;
    for (let steps = 1; steps < 12; steps++) {
      if (!alive || run !== prefetchRun || !navigator.onLine) return;
      try {
        await loadTransposed(steps);
      } catch {
        return;
      }
    }
  }

  async function render() {
    // Capo is a reverse shift: with capo N the shapes are the sounding chords moved down N.
    const steps = mod12(prefs.transpose - capo);
    let result;
    try {
      result = await loadTransposed(steps);
      error.textContent = '';
    } catch (e) {
      if (e.status === 401) throw e;
      error.textContent = e.message;
      return;
    }
    const { text, chord_lines: chordLines, chords: tokens } = result;
    shapes = result.shapes;
    const chordLineSet = new Set(chordLines);
    const tokensByLine = new Map();
    for (const token of tokens) {
      if (!tokensByLine.has(token.line)) tokensByLine.set(token.line, []);
      tokensByLine.get(token.line).push(token);
    }
    sheet.replaceChildren(
      ...text.split('\n').map((line, i) => {
        if (!chordLineSet.has(i)) {
          return h('span', { class: `line ${SECTION_RE.test(line) ? 'section' : 'lyric'}`, text: line });
        }
        // Each chord becomes a tappable span; the text between them is kept as is, so the
        // columns do not move.
        const parts = [];
        let position = 0;
        for (const token of tokensByLine.get(i) ?? []) {
          if (token.start > position) parts.push(line.slice(position, token.start));
          parts.push(
            h('span', { class: 'chord-token', 'data-name': token.name, text: line.slice(token.start, token.end) }),
          );
          position = token.end;
        }
        if (position < line.length) parts.push(line.slice(position));
        return h('span', { class: 'line chord' }, parts);
      }),
    );
    syncLabels();
    syncNext();
  }

  const saveCapo = debounce(async () => {
    try {
      await api.updateSong(id, { capo });
      song.capo = capo;
    } catch (e) {
      error.textContent = e.message;
    }
  }, 500);

  const stepper = (label, onMinus, onPlus, output) =>
    h(
      'div',
      { class: 'stepper' },
      h('button', { type: 'button', 'aria-label': `${label} down`, text: '−', onclick: onMinus }),
      output,
      h('button', { type: 'button', 'aria-label': `${label} up`, text: '+', onclick: onPlus }),
    );
  const shiftKey = (delta) => {
    remember('transpose', mod12(prefs.transpose + delta + 6) - 6); // keep -6..+5 for readability
    render();
  };
  const shiftCapo = (delta) => {
    capo = Math.min(12, Math.max(0, capo + delta));
    saveCapo();
    render();
  };
  const resize = (delta) => {
    font = Math.min(MAX_FONT, Math.max(MIN_FONT, font + delta));
    save(FONT_KEY, font);
    syncLabels();
  };

  playButton.addEventListener('click', () => scroller.toggle());
  speed.addEventListener('input', () => {
    remember('speed', clampSpeed(speed.value));
    save(LAST_SPEED_KEY, prefs.speed); // the next song without a speed of its own starts here
    scroller.speed = prefs.speed;
    syncLabels();
  });
  // Pointing at a chord shows how to play it; clicking it also plays it (like Ultimate Guitar).
  // A tap anywhere else in the column (the lighter area, full height) pauses/resumes scrolling:
  // hands are on the guitar, so the target has to be big.
  const readerBody = h('div', { class: 'reader-body', title: 'Tap to start or stop scrolling' }, sheet);
  const chordAt = (event) => event.target.closest?.('.chord-token');
  const showFor = (token) => {
    const shape = shapes[token.dataset.name];
    if (shape) showChord(token, token.dataset.name, shape);
  };
  readerBody.addEventListener('mouseover', (event) => {
    const token = chordAt(event);
    if (token) showFor(token);
  });
  readerBody.addEventListener('mouseout', (event) => {
    if (chordAt(event)) hideChord();
  });
  readerBody.addEventListener('click', (event) => {
    const token = chordAt(event);
    if (!token) {
      hideChord();
      scroller.toggle();
      return;
    }
    showFor(token); // on a touch screen there is no hover: the tap shows it too
    const shape = shapes[token.dataset.name];
    if (sound && shape) {
      strum(shape.notes);
      token.classList.add('playing');
      setTimeout(() => token.classList.remove('playing'), 250);
    }
  });
  addEventListener('scroll', hideChord, { passive: true });

  // ---- playlist: a widget in the right margin on a wide screen, a slim bar on a narrow one
  const songLink = (songId) => `#/song/${songId}?pl=${playlist.id}`;
  const position = playlist ? playlist.songs.findIndex((entry) => entry.id === id) : -1;
  const neighbour = (delta) => (position < 0 ? null : playlist.songs[position + delta] ?? null);
  const step = (label, text, target) =>
    target
      ? h('a', { class: 'icon small', href: songLink(target.id), 'aria-label': `${label}: ${target.title}`, text })
      : h('span', { class: 'icon small disabled', 'aria-hidden': 'true', text });

  function playlistWidget() {
    if (playlist) {
      return h(
        'aside',
        { class: 'playlist-widget', 'aria-label': 'Playlist' },
        h(
          'div',
          { class: 'widget-head' },
          h('a', { href: `#/playlist/${playlist.id}`, class: 'widget-title', text: playlist.name }),
          h('span', { class: 'muted', text: position < 0 ? '' : `${position + 1}/${playlist.songs.length}` }),
        ),
        h('div', { class: 'widget-steps' }, step('Previous', '‹', neighbour(-1)), step('Next', '›', neighbour(1))),
        h(
          'ol',
          { class: 'widget-list' },
          playlist.songs.map((entry) =>
            h(
              'li',
              { class: entry.id === id ? 'current' : '' },
              h('a', {
                href: songLink(entry.id),
                title: `${entry.title} - ${entry.artist}`,
                'aria-current': entry.id === id ? 'true' : null,
                text: entry.title,
              }),
            ),
          ),
        ),
      );
    }
    return addToPlaylistWidget();
  }

  // Not playing a playlist: offer to put this song into one (a styled menu, see playlistmenu.js).
  const menu = playlistMenu({ songId: id, navigate });
  const themes = themeMenu(); // day or night: switched where it is read
  function addToPlaylistWidget() {
    return h('aside', { class: 'playlist-widget add-widget', 'aria-label': 'Playlist' }, menu.trigger());
  }

  // At the end of the sheet in a playlist: one tap opens the next song and starts scrolling it.
  // (Not automatic: the last line comes into view before the song is over.)
  const nextSong = neighbour(1);
  const nextButton = nextSong
    ? h('a', {
        class: 'next-song',
        href: `${songLink(nextSong.id)}&play=1`,
        text: `Next: ${nextSong.title} ›`,
      })
    : null;
  const atBottom = () => {
    const el = document.scrollingElement;
    return el.scrollTop + el.clientHeight >= el.scrollHeight - 48;
  };
  const syncNext = () => {
    if (nextButton) nextButton.hidden = !atBottom();
  };

  const playlistBar = !playlist
    ? h('nav', { class: 'playlist-bar add-bar', 'aria-label': 'Playlist' }, menu.trigger('wide'))
    : h(
        'nav',
        { class: 'playlist-bar', 'aria-label': 'Playlist' },
        step('Previous', '‹', neighbour(-1)),
        h('a', { href: `#/playlist/${playlist.id}`, class: 'bar-title', text: playlist.name }),
        h('span', { class: 'muted', text: position < 0 ? '' : `${position + 1}/${playlist.songs.length}` }),
        step('Next', '›', neighbour(1)),
      );

  root.append(
    h(
      'main',
      { class: 'reader' },
      h(
        'header',
        { class: 'topbar' },
        h('a', { href: '#/', class: 'icon', 'aria-label': 'Back', text: '←' }),
        h(
          'div',
          { class: 'heading' },
          h('h1', { text: song.title }),
          h('p', { class: 'muted', text: song.artist }),
        ),
        h('button', { class: 'icon', type: 'button', 'aria-label': 'Smaller text', text: 'A−', onclick: () => resize(-1) }),
        h('button', { class: 'icon', type: 'button', 'aria-label': 'Larger text', text: 'A+', onclick: () => resize(1) }),
        h('a', { href: `#/edit/${id}`, class: 'icon', 'aria-label': 'Edit', text: '✎' }),
      ),
      playlistBar,
      error,
      playlistWidget(),
      readerBody,
      nextButton,
      h(
        'footer',
        { class: 'toolbar' },
        h(
          'div',
          { class: 'row-tools' },
          stepper('Key', () => shiftKey(-1), () => shiftKey(1), keyLabel),
          stepper('Capo', () => shiftCapo(-1), () => shiftCapo(1), capoLabel),
        ),
        h('div', { class: 'row-tools' }, playButton, speed, speedLabel, spellingButton, soundButton, themes.trigger('chip')),
      ),
    ),
  );
  document.body.classList.add('reading'); // darker margins around the lighter reading column
  syncPlay();
  syncLabels();
  await render();
  // The button floats just above the toolbar, whatever its height is on this screen.
  document.documentElement.style.setProperty('--toolbar-h', `${root.querySelector('.toolbar').offsetHeight}px`);
  addEventListener('scroll', syncNext, { passive: true });
  addEventListener('resize', syncNext);
  syncNext();
  if (query?.get('play') === '1') {
    // Arrived through "Next": start scrolling at once, and drop the flag from the address so that
    // a reload does not start it again (replaceState does not fire hashchange).
    const rest = new URLSearchParams(query);
    rest.delete('play');
    history.replaceState(null, '', `${location.pathname}${location.search}#/song/${id}${rest.size ? `?${rest}` : ''}`);
    scroller.start();
  }
  prefetch();
  preloadSamples(); // the recordings of the chords, for the first click and for offline use

  return () => {
    alive = false;
    document.body.classList.remove('reading');
    menu.destroy();
    themes.destroy();
    hideChord();
    removeEventListener('scroll', hideChord);
    removeEventListener('scroll', syncNext);
    removeEventListener('resize', syncNext);
    document.documentElement.style.removeProperty('--toolbar-h');
    scroller.stop({ notify: false });
  };
}
