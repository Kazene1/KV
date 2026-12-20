(() => {
  const menu = document.getElementById('site-theme-menu');
  if (!menu) return;

  const trigger = menu.querySelector('summary');
  const choices = [...menu.querySelectorAll('button[data-theme-mode]')];
  const preference = window.matchMedia('(prefers-color-scheme: dark)');
  const root = document.documentElement;
  const isManual = (mode) => mode === 'light' || mode === 'dark';

  let mode = 'system';
  try {
    const stored = localStorage.getItem('theme');
    if (isManual(stored)) mode = stored;
  } catch {
    // Some privacy modes disallow localStorage. The current page still works.
  }

  function showSelection() {
    for (const choice of choices) {
      const active = choice.dataset.themeMode === mode;
      choice.classList.toggle('active', active);
      choice.setAttribute('aria-pressed', String(active));
    }
  }

  function apply(next) {
    mode = next;
    // Normally the original Chirpy Theme remains the controller. The
    // menu and fallback also work if the upstream bundle failed to load.
    try {
      if (typeof Theme !== 'undefined') {
        const current = Theme.isSystemTheme ? 'system' : Theme.resolvedTheme;
        if (current !== mode) Theme.update(mode);
        return;
      }
    } catch {
      // The original controller may throw when storage is blocked.
    }
    root.dataset.bsTheme = isManual(mode) ? mode : preference.matches ? 'dark' : 'light';
    root.toggleAttribute('data-theme-persisted', isManual(mode));
    try {
      if (isManual(mode)) localStorage.setItem('theme', mode);
      else localStorage.removeItem('theme');
    } catch {
      // Keep the DOM update even when the preference can't be saved.
    }
  }

  apply(mode);
  showSelection();
  preference.addEventListener('change', () => {
    if (mode === 'system') apply(mode);
  });

  menu.addEventListener('click', (event) => {
    const choice = event.target.closest('button[data-theme-mode]');
    if (!choice) return;
    apply(choice.dataset.themeMode);
    showSelection();
    menu.open = false;
    trigger.focus();
  });
  menu.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !menu.open) return;
    menu.open = false;
    trigger.focus();
  });
  document.addEventListener('click', (event) => {
    if (menu.open && !menu.contains(event.target)) menu.open = false;
  });
})();
