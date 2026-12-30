import { ApiError, clearToken, getToken } from './api.js';
import { h } from './dom.js';

const root = document.getElementById('app');
const routes = [
  { pattern: /^\/$/, view: () => import('./views/list.js') },
  { pattern: /^\/song\/(\d+)$/, view: () => import('./views/reader.js') },
  { pattern: /^\/new$/, view: () => import('./views/editor.js') },
  { pattern: /^\/import$/, view: () => import('./views/batch.js') },
  { pattern: /^\/edit\/(\d+)$/, view: () => import('./views/editor.js') },
  { pattern: /^\/playlists$/, view: () => import('./views/playlists.js') },
  { pattern: /^\/playlist\/(\d+)$/, view: () => import('./views/playlist.js') },
  { pattern: /^\/tuner$/, view: () => import('./views/tuner.js') },
  { pattern: /^\/login$/, view: () => import('./views/login.js') },
];

const navigate = (path) => {
  location.hash = `#${path}`;
};
let cleanup = null;
let generation = 0;

async function show() {
  const mine = ++generation;
  cleanup?.();
  cleanup = null;
  // The hash is the route; an optional ?query carries context such as the playlist being played.
  const [path, queryString = ''] = (location.hash.slice(1) || '/').split('?');
  const query = new URLSearchParams(queryString);
  document.documentElement.style.removeProperty('--sheet-size');
  window.scrollTo(0, 0);

  if (path !== '/login' && !getToken()) return navigate('/login');
  const route = routes.find((r) => r.pattern.test(path));
  const page = document.createElement('div');
  root.replaceChildren(page);
  if (!route) {
    page.append(h('main', { class: 'center' }, h('p', { text: 'Page not found' }), h('a', { href: '#/', text: 'Home' })));
    return;
  }
  try {
    const params = route.pattern.exec(path).slice(1);
    const view = await route.view();
    const result = await view.mount(page, { params, query, navigate });
    if (mine !== generation) result?.(); // navigated away while loading
    else cleanup = result ?? null;
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) {
      clearToken();
      navigate('/login');
    } else if (mine === generation) {
      page.replaceChildren(
        h(
          'main',
          { class: 'center' },
          h('p', { class: 'error', text: e instanceof ApiError ? e.message : 'Something went wrong' }),
          h('a', { href: '#/', text: 'Home' }),
        ),
      );
      if (!(e instanceof ApiError)) console.error(e);
    }
  }
}

addEventListener('hashchange', show);
show();

// Offline banner. navigator.onLine is only a hint (true on a dead wifi), but it is enough to
// explain why saving or opening a new song fails.
const banner = h('div', { class: 'offline', role: 'status', text: 'Offline - showing saved songs' });
banner.hidden = navigator.onLine;
document.body.append(banner);
addEventListener('online', () => (banner.hidden = true));
addEventListener('offline', () => (banner.hidden = false));

// Service workers need HTTPS (localhost counts); on plain http the app simply works online.
if ('serviceWorker' in navigator) {
  addEventListener('load', () => navigator.serviceWorker.register('/sw.js').catch(() => {}));
}
