// The mechanics of a small menu card that opens next to a button: placing it inside the screen,
// closing it on Escape or a click outside, arrow keys between the entries. What goes into the card
// is up to the caller (playlistmenu.js, thememenu.js).
import { h } from './dom.js';

export function createPopover({ label, className = '' }) {
  const el = h('div', { class: `menu-pop ${className}`.trim(), role: 'dialog', 'aria-label': label });
  el.hidden = true;
  document.body.append(el);
  let anchor = null;

  const items = () => [...el.querySelectorAll('button:not(:disabled), input')];

  function place() {
    if (!anchor || el.hidden) return;
    const a = anchor.getBoundingClientRect();
    const { width, height } = el.getBoundingClientRect();
    // Open towards the middle of the screen: a button in the left margin lines up on its left edge.
    const wanted = a.left + a.width / 2 < innerWidth / 2 ? a.left : a.right - width;
    const left = Math.min(Math.max(8, wanted), innerWidth - width - 8);
    const below = a.bottom + 6;
    const top = below + height <= innerHeight - 8 ? below : Math.max(8, a.top - height - 6);
    el.style.left = `${left}px`;
    el.style.top = `${top}px`;
  }

  function close({ restoreFocus = true } = {}) {
    if (el.hidden) return;
    el.hidden = true;
    anchor?.setAttribute('aria-expanded', 'false');
    if (restoreFocus) anchor?.focus();
    anchor = null;
  }

  function open(button) {
    anchor = button;
    button.setAttribute('aria-expanded', 'true');
    el.hidden = false;
    place();
  }

  const onPointerDown = (event) => {
    if (el.hidden || el.contains(event.target) || anchor?.contains(event.target)) return;
    close({ restoreFocus: false });
  };
  const onKeyDown = (event) => {
    if (el.hidden) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      const list = items();
      const next = list.indexOf(document.activeElement) + (event.key === 'ArrowDown' ? 1 : -1);
      list[(next + list.length) % list.length]?.focus();
      event.preventDefault();
    }
  };
  addEventListener('pointerdown', onPointerDown);
  addEventListener('keydown', onKeyDown);
  addEventListener('resize', place);
  addEventListener('scroll', place, { passive: true });

  return {
    el,
    open,
    close,
    place,
    items,
    isOpen: () => !el.hidden,
    anchor: () => anchor,
    destroy() {
      removeEventListener('pointerdown', onPointerDown);
      removeEventListener('keydown', onKeyDown);
      removeEventListener('resize', place);
      removeEventListener('scroll', place);
      el.remove();
    },
  };
}
