// The colour theme menu: a button that opens a card of themes, each with a swatch (margin,
// reading column, accent). Picking one applies it at once and keeps the card open, so several can
// be tried in a row.
import { h } from './dom.js';
import { createPopover } from './popover.js';

const swatch = (id) => h('span', { class: 'theme-swatch', 'data-theme': id, 'aria-hidden': 'true' });
const autoSwatch = () =>
  h(
    'span',
    { class: 'theme-swatch auto', 'aria-hidden': 'true' },
    h('span', { 'data-theme': 'night' }),
    h('span', { 'data-theme': 'paper' }),
  );

export function themeMenu() {
  const popover = createPopover({ label: 'Colour theme', className: 'theme-pop' });
  const themes = window.chordbookTheme;

  function row({ id, name, hint, icon }) {
    const chosen = themes.current() === id;
    return h(
      'button',
      {
        type: 'button',
        class: `menu-item theme-item${chosen ? ' in' : ''}`,
        role: 'menuitemradio',
        'aria-checked': chosen ? 'true' : 'false',
        onclick: () => {
          themes.set(id);
          render();
          popover.items().find((b) => b.dataset.themeId === id)?.focus();
        },
        'data-theme-id': id,
      },
      h('span', { class: 'menu-mark', 'aria-hidden': 'true', text: chosen ? '✓' : '' }),
      icon,
      h('span', { class: 'menu-name', text: name }),
      hint ? h('span', { class: 'theme-hint', text: hint }) : null,
    );
  }

  function render() {
    popover.el.replaceChildren(
      h('div', { class: 'menu-title', text: 'Colour theme' }),
      h(
        'div',
        { class: 'menu-list', role: 'menu' },
        themes.themes.map((theme) => row({ ...theme, icon: swatch(theme.id) })),
        row({ id: themes.auto, name: 'Auto', hint: 'follow the system', icon: autoSwatch() }),
      ),
    );
    popover.place();
  }

  return {
    // `className` is how the button looks where it sits ('icon' in the library, 'chip' in the reader).
    trigger(className = 'icon') {
      return h('button', {
        type: 'button',
        class: className,
        'aria-label': 'Colour theme',
        'aria-haspopup': 'dialog',
        'aria-expanded': 'false',
        text: '◐',
        onclick: (event) => {
          if (popover.isOpen() && popover.anchor() === event.currentTarget) {
            popover.close();
            return;
          }
          popover.open(event.currentTarget);
          render();
          popover.items().find((b) => b.getAttribute('aria-checked') === 'true')?.focus();
        },
      });
    },
    destroy: () => popover.destroy(),
  };
}
