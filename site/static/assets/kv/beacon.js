/* 页面浏览打点（无 Cookie、无第三方）。
 *
 * 只上报当前路径，服务端自行记录时间、脱敏 IP 与 UA。
 * 不想被统计的访客可以设置 localStorage.kv-no-track = "1"，
 * 浏览器开启 DNT 时脚本也会自动停用。
 */
(function () {
  'use strict';

  try {
    if (navigator.doNotTrack === '1' || window.doNotTrack === '1') return;
    if (localStorage.getItem('kv-no-track') === '1') return;
  } catch {
    /* 隐私模式下 localStorage 可能不可用，继续打点即可 */
  }

  const path = location.pathname;
  if (!path || path.startsWith('/admin')) return;

  const payload = JSON.stringify({ path });

  function send() {
    if (navigator.sendBeacon) {
      const blob = new Blob([payload], { type: 'application/json' });
      navigator.sendBeacon('/api/visit', blob);
      return;
    }
    fetch('/api/visit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: payload,
      keepalive: true,
      credentials: 'same-origin',
    }).catch(() => {});
  }

  // 等首屏渲染完成再发，避免和关键资源抢带宽。
  if (document.readyState === 'complete') {
    send();
  } else {
    window.addEventListener('load', send, { once: true });
  }
})();
