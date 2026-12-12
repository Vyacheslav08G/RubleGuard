// Run before the header so the first frame uses the selected palette.
(() => {
  const key = 'rg-theme-v10';
  const body = document.body;
  const lab = body.classList.contains('studio-page');
  const root = document.documentElement;
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  let dark = false;
  try { dark = localStorage.getItem(key) === 'dark'; } catch {}
  let button, fallbackTimer;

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

  function change(next) {
    if (next === dark) return;
    dark = next;
    if (reduced.matches || document.hidden) {
      apply();
    } else if (document.startViewTransition) {
      // The new snapshot must contain the final button colors, too.
      document.startViewTransition(apply);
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
      change(!dark);
      try { localStorage.setItem(key, dark ? 'dark' : 'light'); } catch {}
    });
  });
  window.addEventListener('storage', event => {
    if (event.key === key || event.key === null) change(event.newValue === 'dark');
  });
})();
