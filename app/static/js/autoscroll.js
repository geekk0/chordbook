// requestAnimationFrame auto-scroll. The position is kept as a float: browsers (iOS in
// particular) round fractional scrollTop values, so slow speeds would never move if we read
// the position back every frame.
export class Autoscroller {
  constructor({ onChange }) {
    this.onChange = onChange;
    this.speed = 25; // px per second
    this.running = false;
    this.#frame = 0;
    this.#wakeLock = null;
    this.#onVisibility = () => {
      if (this.running && document.visibilityState === 'visible') this.#lockScreen();
    };
  }

  #frame;
  #wakeLock;
  #onVisibility;
  #pos = 0;
  #written = 0;
  #last = 0;

  start() {
    if (this.running) return;
    const el = document.scrollingElement;
    this.#pos = this.#written = el.scrollTop;
    this.#last = performance.now();
    this.running = true;
    this.#frame = requestAnimationFrame((t) => this.#tick(t));
    document.addEventListener('visibilitychange', this.#onVisibility);
    this.#lockScreen();
    this.onChange();
  }

  stop({ notify = true } = {}) {
    if (!this.running) return;
    this.running = false;
    cancelAnimationFrame(this.#frame);
    document.removeEventListener('visibilitychange', this.#onVisibility);
    this.#wakeLock?.release().catch(() => {});
    this.#wakeLock = null;
    if (notify) this.onChange();
  }

  toggle() {
    if (this.running) this.stop();
    else this.start();
  }

  #tick(now) {
    if (!this.running) return;
    const el = document.scrollingElement;
    // The user scrolled by hand: continue from where they are.
    if (Math.abs(el.scrollTop - this.#written) > 2) this.#pos = el.scrollTop;
    this.#pos += (this.speed * (now - this.#last)) / 1000;
    this.#last = now;
    const max = el.scrollHeight - el.clientHeight;
    if (this.#pos >= max) {
      el.scrollTop = max;
      this.stop();
      return;
    }
    el.scrollTop = this.#pos;
    this.#written = el.scrollTop;
    this.#frame = requestAnimationFrame((t) => this.#tick(t));
  }

  async #lockScreen() {
    try {
      this.#wakeLock = await navigator.wakeLock?.request('screen');
    } catch {
      /* not supported, or denied (battery saver): scrolling still works */
    }
  }
}
