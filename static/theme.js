/* 登录/注册页面的全局背景主题（只读设置，不提供修改入口）。 */
(async function () {
  const node = document.getElementById('pageMedia');
  if (!node) return;
  let lastSignature = '';
  function colorWithAlpha(hex, alpha) {
    const raw = String(hex || '').replace('#', '');
    if (!/^[0-9a-fA-F]{6}$/.test(raw)) return `rgba(243,246,250,${alpha})`;
    const r = parseInt(raw.slice(0, 2), 16);
    const g = parseInt(raw.slice(2, 4), 16);
    const b = parseInt(raw.slice(4, 6), 16);
    return `rgba(${r},${g},${b},${Math.max(0, Math.min(1, Number(alpha) || 0))})`;
  }
  async function refresh() {
    try {
      const response = await fetch('/api/settings', { credentials: 'same-origin', cache: 'no-store' });
      if (!response.ok) return;
      const settings = await response.json();
      const signature = JSON.stringify(settings);
      if (signature === lastSignature) return;
      lastSignature = signature;
      const page = settings.page || {};
      const active = (page.media || []).find(item => item.id === page.active);
      node.innerHTML = '';
      if (active) {
        const media = document.createElement(active.type === 'video' ? 'video' : 'img');
        media.className = 'bg-media-item';
        media.src = active.url;
        media.style.opacity = String((Number(page.opacity) || 0) / 100);
        if (active.type === 'video') {
          media.muted = true; media.autoplay = true; media.loop = true; media.playsInline = true;
        }
        node.appendChild(media);
      } else {
        node.style.background = colorWithAlpha(page.color, (Number(page.opacity) || 0) / 100);
      }
      document.documentElement.style.setProperty('--page-bg-color', page.color || '#f3f6fa');
      const icon = document.getElementById('appIcon');
      if (icon) icon.href = settings.icon_url || 'data:,';
    } catch (error) {
      /* 背景加载失败不影响登录。 */
    }
  }
  await refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, 10000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
})();
