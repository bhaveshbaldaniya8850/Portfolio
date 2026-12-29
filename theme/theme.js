// Light and dark theme. Loaded in <head> without defer, so a saved choice applies before the page is drawn.
(() => {
  const FIRST_VISIT = 'dark'; // what someone sees before they use the switch
  const root = document.documentElement;
  const read = () => { try { return localStorage.getItem('theme'); } catch { return null; } };
  const save = theme => { try { localStorage.setItem('theme', theme); } catch { /* storage is blocked */ } };

  const saved = read();
  root.dataset.theme = saved === 'light' || saved === 'dark' ? saved : FIRST_VISIT;

  document.addEventListener('DOMContentLoaded', () => {
    const button = document.querySelector('.theme-switch');
    const label = () => {
      const next = root.dataset.theme === 'light' ? 'dark' : 'light';
      button.setAttribute('aria-label', `Switch to ${next} theme`);
      button.title = `Switch to ${next} theme`;
      return next;
    };
    label();

    button.addEventListener('click', () => {
      const next = label();
      const apply = () => { root.dataset.theme = next; label(); };
      save(next);
      if (!document.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) return apply();

      // The new theme opens as a circle from the switch
      const box = button.getBoundingClientRect();
      const x = box.left + box.width / 2, y = box.top + box.height / 2;
      const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
      root.classList.add('theme-turning');
      const turn = document.startViewTransition(apply);
      turn.ready.then(() => root.animate(
        { clipPath: [`circle(0 at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
        { duration: 550, easing: 'ease-in-out', pseudoElement: '::view-transition-new(root)' },
      )).catch(() => { /* skipped by the browser: the theme has still changed */ });
      turn.finished.finally(() => root.classList.remove('theme-turning'));
    });
  });
})();
