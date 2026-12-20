(() => {
  const years = document.querySelectorAll('[data-kv-copyright-year]');
  if (!years.length) return;

  let format;
  try {
    format = new Intl.DateTimeFormat('en-US', {
      year: 'numeric',
      timeZone: years[0].dataset.kvCopyrightYear,
    });
  } catch {
    // Keep the build-time year if this browser doesn't recognize the time zone.
    return;
  }

  function refresh() {
    const year = format.format(new Date());
    for (const element of years) {
      if (element.textContent !== year) element.textContent = year;
      if (element.dateTime !== year) element.dateTime = year;
    }
  }

  refresh();
  window.addEventListener('pageshow', refresh);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) refresh();
  });
  // Also update a page left open over New Year's midnight.
  window.setInterval(() => {
    if (!document.hidden) refresh();
  }, 60_000);
})();
