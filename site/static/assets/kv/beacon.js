// First-party, opt-in page views. No cookies, referrer, query or fragment.
(() => {
  if (navigator.doNotTrack === '1' || window.doNotTrack === '1' || navigator.globalPrivacyControl) return;
  try {
    if (localStorage.getItem('kv-no-track') === '1') return;
  } catch {
    // Storage may be unavailable even though site-level collection was enabled.
  }
  const send = () => fetch('/api/visit', {
    method: 'POST',
    credentials: 'omit',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path: location.pathname }),
    keepalive: true,
  }).catch(() => {});
  if (document.readyState === 'complete') send();
  else window.addEventListener('load', send, { once: true });
})();
