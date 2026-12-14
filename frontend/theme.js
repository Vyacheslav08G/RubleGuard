// Run before the header so the first frame uses the selected palette.
(() => {
  const key = 'rg-theme-v10';
  const body = document.body;
  const lab = body.classList.contains('studio-page');
  const root = document.documentElement;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let dark = false;
  try {
    const saved = localStorage.getItem(key) || localStorage.getItem('rg-site24-theme');
    dark = saved === 'dark';
    if (saved && !localStorage.getItem(key)) localStorage.setItem(key, saved);
  } catch {}
  let button, fallbackTimer, transition;

  function apply() {
    body.classList.toggle(lab ? 'light' : 'dark', lab ? !dark : dark);
    root.style.colorScheme = dark ? 'dark' : 'light';
    document.querySelector('meta[name=theme-color]').content =
      getComputedStyle(body).getPropertyValue('--rg-bg').trim();
    if (!button) return;
    button.setAttribute('aria-pressed', String(dark));
    button.setAttribute('aria-label', dark ? 'Включить светлую тему' : 'Включить тёмную тему');
    if (!lab) button.querySelector('use').setAttribute('href', dark ? '#sun' : '#moon');
    const appearance = document.getElementById('rgAppearance');
    if (appearance) appearance.value = dark ? 'dark' : 'light';
  }

  function change(next, origin) {
    if (next === dark) return;
    transition?.skipTransition();
    dark = next;
    if (reduced.matches || document.hidden) {
      apply();
    } else if (document.startViewTransition) {
      // Cross-tab changes use a plain fade. A click reveals the palette from the switch.
      if (origin) {
        const {left, top, width, height} = origin.getBoundingClientRect();
        const x = left + width / 2, y = top + height / 2;
        const radius = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
        root.style.setProperty('--rg-origin', x + 'px ' + y + 'px');
        root.style.setProperty('--rg-radius-end', Math.ceil(radius) + 'px');
      }
      root.classList.toggle('rg-reveal', !!origin);
      const current = transition = document.startViewTransition(apply);
      // Skipping an in-flight transition rejects ready, but still applies the update.
      current.ready.catch(() => {});
      current.finished.then(() => {
        if (transition !== current) return;
        transition = null;
        root.classList.remove('rg-reveal');
      });
    } else {
      root.classList.add('rg-theme-fade');
      apply();
      clearTimeout(fallbackTimer);
      fallbackTimer = setTimeout(() => root.classList.remove('rg-theme-fade'), 400);
    }
  }

  apply();
  document.addEventListener('DOMContentLoaded', () => {
    button = document.getElementById('theme');
    apply();
    button.addEventListener('click', () => {
      change(!dark, button);
      try { localStorage.setItem(key, dark ? 'dark' : 'light'); } catch {}
    });
  });
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) change(event.newValue === 'dark');
  });
})();
