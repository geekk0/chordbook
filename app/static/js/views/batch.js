// Import many songs: paste links or load a browser's bookmarks file, let the page fetch them one
// by one (slowly, and stopping if the site starts refusing), look through what came back, and save
// the ones you want. Every page goes through the same single-song import as "New song", so the same
// safety checks apply; nothing is saved without being listed here first.
import { api, clearToken } from '../api.js';
import { h } from '../dom.js';
import { load, remove, save } from '../storage.js';

const KEY = 'chordbook.batch';
const MAX_PER_RUN = 40; // be gentle: a longer list is fetched in several runs
// Milliseconds between two pages [least, most]. Ultimate Guitar is the slow, careful one: a burst
// of requests is what gets an address blocked. (Exported so a test can speed it up.)
export const PACE = { ug: [4000, 6500], other: [1500, 3000] };

const KIND_LABEL = {
  'not-chords': 'not a chord page (tabs, ukulele, bass…)',
  unsupported: 'not supported: its chords are not text in the words (paste the text)',
  'other-site': 'other site, not included',
  known: 'already in the library',
};

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const hostOf = (item) => new URL(item.url).hostname;
const between = ([least, most]) => least + Math.random() * (most - least);

// A readable name before the page has been fetched: the bookmark's title, or the link's slug.
function label(item) {
  if (item.title) return item.title;
  const parts = new URL(item.url).pathname.split('/').filter(Boolean);
  const slug = (parts.at(-1) ?? item.url).replace(/-(chords|tabs|ukulele|bass|pro|official|power)-\d+$/, '');
  return slug.replace(/[-_]+/g, ' ');
}

export async function mount(root, { navigate }) {
  let items = load(KEY, []).map((item) => (item.state === 'fetching' ? { ...item, state: 'queued' } : item));
  let includeOther = false;
  let busy = null; // 'fetch' while the pages are being fetched, 'save' while songs are saved
  let stopRequested = false;
  let alive = true;
  let notice = '';

  const persist = () => {
    // Previews can be large; if the storage is full the batch just cannot be resumed after a reload.
    save(KEY, items);
  };
  const count = (state) => items.filter((item) => item.state === state).length;
  const signedOut = () => {
    clearToken();
    navigate('/login');
  };

  // ---------- adding links
  const links = h('textarea', {
    rows: '5',
    spellcheck: 'false',
    placeholder: 'One link per line, e.g.\nhttps://tabs.ultimate-guitar.com/tab/…-chords-1234',
    'aria-label': 'Links to import',
  });
  const fileInput = h('input', { type: 'file', accept: '.html,.htm,text/html', 'aria-label': 'Bookmarks file' });
  const other = h('input', { type: 'checkbox', id: 'include-other' });
  const message = h('p', { class: 'muted status', role: 'status' });

  function decide(planned) {
    if (planned.known_song_id) return { state: 'skipped', reason: 'known' };
    if (planned.kind === 'ug-other') return { state: 'skipped', reason: 'not-chords' };
    if (planned.kind === 'unsupported') return { state: 'skipped', reason: 'unsupported' };
    if (planned.kind === 'other' && !includeOther) return { state: 'skipped', reason: 'other-site' };
    return { state: 'queued' };
  }

  function take(plan, ignored = 0) {
    const have = new Set(items.map((item) => item.url));
    let added = 0;
    for (const planned of plan.items) {
      if (have.has(planned.url)) continue;
      items.push({
        url: planned.url,
        title: planned.title,
        kind: planned.kind,
        songId: planned.known_song_id,
        ...decide(planned),
      });
      added += 1;
    }
    persist();
    const queued = count('queued');
    message.textContent =
      `Added ${added} new link${added === 1 ? '' : 's'}; ${queued} waiting to be fetched in total.` +
      (ignored ? ` ${ignored} line${ignored === 1 ? ' was' : 's were'} not a link or a repeat.` : '');
    renderAll();
  }

  async function addFromText() {
    const lines = links.value.split('\n').map((line) => line.trim()).filter(Boolean);
    if (!lines.length) return;
    message.textContent = 'Checking…';
    try {
      const plan = await api.planLinks(lines);
      take(plan, lines.length - plan.items.length);
      links.value = '';
    } catch (e) {
      if (e.status === 401) return signedOut();
      message.textContent = e.status === 422 ? 'Too many links at once (500 at most).' : e.message;
    }
  }

  async function addFromFile() {
    const file = fileInput.files[0];
    if (!file) return;
    message.textContent = `Reading ${file.name}…`;
    try {
      const plan = await api.planBookmarks(await file.text());
      const chordPages = plan.items.filter((item) => item.kind === 'ug-chords').length;
      take(plan);
      message.textContent += ` The file has ${plan.items.length} links, ${chordPages} of them Ultimate Guitar chord pages.`;
    } catch (e) {
      if (e.status === 401) return signedOut();
      message.textContent = e.status === 422 ? 'That file is too large (3 MB at most).' : e.message;
    } finally {
      fileInput.value = '';
    }
  }

  other.addEventListener('change', () => {
    includeOther = other.checked;
    for (const item of items) {
      if (item.kind !== 'other') continue;
      if (includeOther && item.reason === 'other-site') Object.assign(item, { state: 'queued', reason: undefined });
      else if (!includeOther && item.state === 'queued') Object.assign(item, { state: 'skipped', reason: 'other-site' });
    }
    persist();
    renderAll();
  });

  // ---------- fetching, one page at a time
  const stopWith = (text) => {
    notice = text;
    stopRequested = true;
  };

  async function interruptibleWait(ms) {
    for (let waited = 0; waited < ms && alive && !stopRequested; waited += 250) await wait(250);
  }

  async function run() {
    if (busy) return;
    busy = 'fetch';
    stopRequested = false;
    notice = '';
    let fetched = 0;
    let softFailures = 0;
    const blocked = new Set(); // sites that began refusing during this run: left alone, the rest goes on
    const served = new Set(); // sites that have answered at least once during this run
    const eligible = (candidate) => candidate.state === 'queued' && !blocked.has(hostOf(candidate));
    renderAll();
    while (alive && !stopRequested) {
      const item = items.find(eligible);
      if (!item) break;
      if (fetched >= MAX_PER_RUN) {
        notice = `Paused after ${MAX_PER_RUN} pages to be gentle with the site. Press the button again to go on.`;
        break;
      }
      item.state = 'fetching';
      renderAll();
      try {
        const preview = await api.importUrl(item.url);
        const notChords = Boolean(preview.tab_type) && preview.tab_type !== 'Chords';
        Object.assign(item, {
          state: 'ready',
          tabType: preview.tab_type,
          selected: !notChords, // tabs, ukulele...: shown, but not ticked
          warning: notChords ? `Ultimate Guitar type: ${preview.tab_type}` : undefined,
          title: preview.title,
          artist: preview.artist,
          content: preview.content,
          error: undefined,
        });
        served.add(hostOf(item));
        softFailures = 0;
      } catch (e) {
        if (e.status === 401) {
          busy = null;
          return signedOut();
        }
        if (e.status === 0) {
          // The server itself is down: nothing can go on.
          item.state = 'queued';
          stopWith('The server is unreachable. Check it and press the button again.');
          break;
        }
        if (e.status === 429) {
          const host = hostOf(item);
          if (item.kind !== 'ug-chords' && !served.has(host)) {
            // Refused at the very first request: that site turns away automated requests for good;
            // waiting will not help, and it must not hold up the others.
            item.state = 'failed';
            item.error = `${host} refuses automated requests. Paste the text from "New song" instead.`;
          } else {
            // A site that was answering and now refuses is being asked too fast: leave it alone for
            // now, keep its pages, and carry on with the others.
            item.state = 'queued';
            blocked.add(host);
          }
          softFailures = 0;
          fetched += 1;
          persist();
          renderAll();
          const next429 = items.find(eligible);
          if (next429) await interruptibleWait(between(next429.kind === 'ug-chords' ? PACE.ug : PACE.other));
          continue;
        }
        item.state = 'failed';
        item.error = e.message;
        // A 200 page without a song, twice in a row, is what a bot-protection page looks like.
        softFailures = e.status === 502 && item.kind === 'ug-chords' ? softFailures + 1 : 0;
        if (softFailures >= 2) {
          stopWith('Pages without a song keep coming back: the site may be blocking us. Wait a while before going on.');
          break;
        }
      }
      fetched += 1;
      persist();
      renderAll();
      const next = items.find(eligible);
      if (next) await interruptibleWait(between(next.kind === 'ug-chords' ? PACE.ug : PACE.other));
    }
    if (blocked.size && !notice) {
      const hosts = [...blocked].join(', ');
      notice = `${hosts} ${blocked.size === 1 ? 'is' : 'are'} refusing requests. Wait ten to fifteen minutes before going on; its pages are kept.`;
    }
    busy = null;
    persist();
    renderAll();
  }

  // ---------- saving what was chosen
  async function saveSelected() {
    const chosen = items.filter((item) => item.state === 'ready' && item.selected);
    if (!chosen.length) return;
    busy = 'save';
    notice = '';
    renderAll();
    for (const item of chosen) {
      try {
        const song = await api.createSong({
          title: item.title.trim() || 'Untitled',
          artist: item.artist.trim(),
          content: item.content,
          capo: 0,
          source_urls: [item.url],
        });
        Object.assign(item, { state: 'saved', songId: song.id, error: undefined });
      } catch (e) {
        if (e.status === 401) {
          busy = null;
          return signedOut();
        }
        item.error = e.message;
      }
      persist();
      renderAll();
    }
    busy = null;
    notice = `Saved ${count('saved')} song${count('saved') === 1 ? '' : 's'}.`;
    renderAll();
  }

  // ---------- the list
  const summary = h('p', { class: 'muted status', 'aria-live': 'polite' });
  const rows = h('ul', { class: 'songs batch-list' });
  const controls = h('div', { class: 'batch-controls' });
  const notices = h('p', { class: 'batch-notice', role: 'status' });

  function row(item) {
    const head = h('span', { class: `batch-state ${item.state}`, text: stateText(item) });
    const remove = h('button', {
      type: 'button',
      class: 'icon small batch-remove',
      'aria-label': `Remove ${label(item)} from the list`,
      text: '✕',
      disabled: item.state === 'fetching',
      onclick: () => {
        items = items.filter((candidate) => candidate !== item);
        persist();
        renderAll();
      },
    });
    if (item.state === 'ready') {
      const checkbox = h('input', { type: 'checkbox', 'aria-label': `Save ${item.title}`, checked: item.selected });
      checkbox.addEventListener('change', () => {
        item.selected = checkbox.checked;
        persist();
        renderControls();
      });
      const title = h('input', { value: item.title, maxlength: '200', 'aria-label': 'Title' });
      const artist = h('input', { value: item.artist, maxlength: '200', placeholder: 'Artist', 'aria-label': 'Artist' });
      title.addEventListener('input', () => ((item.title = title.value), persist()));
      artist.addEventListener('input', () => ((item.artist = artist.value), persist()));
      return h(
        'li',
        { class: 'batch-row ready' },
        h(
          'div',
          { class: 'batch-top' },
          checkbox,
          head,
          h('span', { class: 'batch-host', text: new URL(item.url).hostname }),
          remove,
        ),
        item.warning ? h('p', { class: 'batch-warning', text: `${item.warning}. Not ticked: tick it to save anyway.` }) : null,
        h('div', { class: 'batch-fields' }, title, artist),
        h('details', {}, h('summary', { text: 'Preview' }), h('pre', { class: 'batch-preview', text: item.content })),
      );
    }
    const name = item.songId
      ? h('a', { href: `#/song/${item.songId}`, text: label(item) })
      : h('span', { class: 'batch-name', text: label(item) });
    return h(
      'li',
      { class: `batch-row ${item.state}` },
      h('div', { class: 'batch-top' }, head, name, remove),
      item.error ? h('p', { class: 'error batch-error', text: item.error }) : null,
    );
  }

  function stateText(item) {
    if (item.state === 'skipped') return KIND_LABEL[item.reason] ?? 'skipped';
    return { queued: 'waiting', fetching: 'fetching…', ready: 'ready', failed: 'failed', saved: 'saved' }[item.state];
  }

  function renderControls() {
    const queued = count('queued');
    const chosen = items.filter((item) => item.state === 'ready' && item.selected).length;
    const stop = h('button', { type: 'button', text: 'Stop', onclick: () => (stopRequested = true) });
    const go = h('button', {
      type: 'button',
      class: 'primary',
      disabled: Boolean(busy) || !queued,
      text: queued ? `Fetch ${Math.min(queued, MAX_PER_RUN)} page${queued === 1 ? '' : 's'}` : 'Nothing to fetch',
      onclick: run,
    });
    const saveButton = h('button', {
      type: 'button',
      class: 'primary',
      disabled: Boolean(busy) || !chosen,
      text: `Save ${chosen} selected`,
      onclick: saveSelected,
    });
    const discard = h('button', {
      type: 'button',
      class: 'danger',
      disabled: Boolean(busy),
      text: 'Clear the list',
      onclick: () => {
        if (!confirm('Clear the list? Songs already saved stay in the library.')) return;
        items = [];
        remove(KEY);
        notice = '';
        message.textContent = '';
        renderAll();
      },
    });
    controls.replaceChildren(
      ...(items.length
        ? [busy === 'fetch' ? stop : go, saveButton, h('a', { href: '#/', class: 'button', text: 'Library' }), discard]
        : []),
    );
    const seconds = Math.round(((PACE.ug[0] + PACE.ug[1]) / 2000) * Math.min(queued, MAX_PER_RUN));
    notices.textContent = notice || (queued && !busy ? `About ${Math.ceil(seconds / 60)} min for ${Math.min(queued, MAX_PER_RUN)} Ultimate Guitar pages, one every few seconds.` : '');
  }

  function renderAll() {
    if (!alive) return;
    rows.replaceChildren(...items.map(row));
    const parts = [
      [count('ready'), 'ready to review'],
      [count('queued') + count('fetching'), 'waiting'],
      [count('saved'), 'saved'],
      [count('failed'), 'failed'],
      [count('skipped'), 'skipped'],
    ].filter(([n]) => n);
    summary.textContent = items.length ? `${items.length} links: ${parts.map(([n, t]) => `${n} ${t}`).join(', ')}.` : '';
    renderControls();
  }

  root.append(
    h(
      'main',
      { class: 'page' },
      h(
        'header',
        { class: 'topbar' },
        h('a', { href: '#/new', class: 'icon', 'aria-label': 'Back', text: '←' }),
        h('h1', { text: 'Import several songs' }),
      ),
      h(
        'section',
        { class: 'card' },
        links,
        h('button', { type: 'button', text: 'Add these links', onclick: addFromText }),
        h('p', { class: 'muted', text: 'or a bookmarks file exported from your browser (an .html file):' }),
        fileInput,
        h('label', { class: 'batch-option' }, other, ' Also fetch other sites (the page is guessed from its text: check each one)'),
        message,
      ),
      summary,
      controls,
      notices,
      rows,
    ),
  );
  fileInput.addEventListener('change', addFromFile);
  renderAll();
  if (items.length) message.textContent = `Continuing the list from last time (${items.length} links).`;

  return () => {
    alive = false;
    stopRequested = true;
  };
}
