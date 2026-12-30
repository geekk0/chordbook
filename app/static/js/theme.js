// Colour theme. A classic script, loaded in <head> before the stylesheet, so the right colours
// are on the page from the first paint (a module would run after it and the page would flash).
// The colours themselves are CSS (css/app.css, one [data-theme] block per theme); this file only
// knows the names, remembers the choice and puts it on <html>. The menu is js/thememenu.js.
(function () {
  var KEY = 'chordbook.theme'; // stored like every other setting: as JSON
  var THEMES = [
    { id: 'night', name: 'Night' },
    { id: 'graphite', name: 'Graphite' },
    { id: 'forest', name: 'Forest' },
    { id: 'paper', name: 'Paper', hint: 'light' },
    { id: 'contrast', name: 'High contrast' },
  ];
  var DEFAULT = 'night';
  var AUTO = 'auto'; // follow the system: Paper by day (a light system), Night otherwise
  var query = window.matchMedia ? window.matchMedia('(prefers-color-scheme: light)') : null;

  function read() {
    try {
      var value = JSON.parse(localStorage.getItem(KEY));
      if (value === AUTO || THEMES.some(function (t) { return t.id === value; })) return value;
    } catch (e) {
      /* no storage, or garbage in it: the default */
    }
    return DEFAULT;
  }

  function resolve(choice) {
    return choice === AUTO ? (query && query.matches ? 'paper' : 'night') : choice;
  }

  // The browser chrome (address bar, form controls) should match the page.
  function syncMeta() {
    var style = getComputedStyle(document.documentElement);
    var color = document.querySelector('meta[name="theme-color"]');
    var scheme = document.querySelector('meta[name="color-scheme"]');
    if (color && style.getPropertyValue('--bg').trim()) color.setAttribute('content', style.getPropertyValue('--bg').trim());
    if (scheme && style.colorScheme) scheme.setAttribute('content', style.colorScheme);
  }

  var choice = read();
  function apply() {
    document.documentElement.setAttribute('data-theme', resolve(choice));
    syncMeta();
  }

  window.chordbookTheme = {
    themes: THEMES,
    auto: AUTO,
    current: function () {
      return choice;
    },
    set: function (id) {
      choice = id;
      try {
        localStorage.setItem(KEY, JSON.stringify(id));
      } catch (e) {
        /* the choice just lasts until the page is closed */
      }
      apply();
    },
  };

  apply();
  // The <meta> tags are not there yet while <head> is being read, and the stylesheet is not
  // applied: set them once the page is ready.
  document.addEventListener('DOMContentLoaded', syncMeta);
  if (query && query.addEventListener) {
    query.addEventListener('change', function () {
      if (choice === AUTO) apply();
    });
  }
})();
