/* Shared auth guard, theme toggle, sidebar mobile drawer, and API health badge. */
'use strict';

window.VisionLayout = (() => {
  const THEME_KEY = 'perpus-theme';

  function applyTheme(dark) {
    document.documentElement.classList.toggle('dark', dark);
    const sun = document.getElementById('icon-sun');
    const moon = document.getElementById('icon-moon');
    if (sun) sun.classList.toggle('hidden', !dark);
    if (moon) moon.classList.toggle('hidden', dark);
  }

  function initTheme() {
    const saved = localStorage.getItem(THEME_KEY);
    const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    applyTheme(saved ? saved === 'dark' : prefersDark);

    const btn = document.getElementById('btn-theme');
    if (btn) {
      btn.addEventListener('click', () => {
        const next = !document.documentElement.classList.contains('dark');
        localStorage.setItem(THEME_KEY, next ? 'dark' : 'light');
        applyTheme(next);
        window.dispatchEvent(new CustomEvent('vision-theme-change', { detail: { dark: next } }));
      });
    }
  }

  function initSidebar() {
    const sidebar = document.getElementById('sidebar');
    const overlay = document.getElementById('sidebar-overlay');
    const openBtn = document.getElementById('btn-sidebar-open');
    const closeBtn = document.getElementById('btn-sidebar-close');
    const close = () => {
      sidebar?.classList.add('-translate-x-full');
      overlay?.classList.add('hidden');
    };
    openBtn?.addEventListener('click', () => {
      sidebar?.classList.remove('-translate-x-full');
      overlay?.classList.remove('hidden');
    });
    closeBtn?.addEventListener('click', close);
    overlay?.addEventListener('click', close);
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape' && sidebar && !sidebar.classList.contains('-translate-x-full')) {
        close();
      }
    });
  }

  function initUser() {
    if (window.PerpusAuth) {
      PerpusAuth.guard();
      const user = PerpusAuth.currentUser();
      const nameEl = document.getElementById('header-username');
      if (nameEl && user?.username) nameEl.textContent = user.username;
      const logoutBtn = document.getElementById('btn-logout');
      if (logoutBtn) logoutBtn.addEventListener('click', () => PerpusAuth.logout());
    }
  }

  async function refreshHealthBadge() {
    const label = document.getElementById('conn-label');
    const sub = document.getElementById('conn-sublabel');
    const ping = document.getElementById('conn-ping');
    const liveBadge = document.getElementById('nav-live-badge');
    if (!label || !sub || !window.VisionApi) return;
    try {
      const h = await VisionApi.get('/health');
      const active = (h.running_workers || 0) > 0;
      label.textContent = active ? 'Vision Engine Aktif' : 'API Siap · Worker Idle';
      sub.textContent = `${h.model || '-'} · ${h.connected_cameras}/${h.total_cameras} kamera terhubung`;
      if (ping) ping.classList.toggle('hidden', !active);
      if (liveBadge) liveBadge.classList.toggle('hidden', !active);
    } catch {
      label.textContent = 'Backend Offline';
      sub.textContent = 'Server API tidak dapat dihubungi';
      if (ping) ping.classList.add('hidden');
      if (liveBadge) liveBadge.classList.add('hidden');
    }
  }

  function initClock() {
    const el = document.getElementById('clock');
    if (!el) return;
    const tick = () => { el.textContent = new Date().toLocaleTimeString('id-ID'); };
    tick();
    setInterval(tick, 1000);
  }

  function init() {
    initUser();
    initTheme();
    initSidebar();
    initClock();
    refreshHealthBadge();
    setInterval(refreshHealthBadge, 8000);
  }

  return { init, refreshHealthBadge };
})();

document.addEventListener('DOMContentLoaded', () => {
  window.VisionLayout.init();
});
