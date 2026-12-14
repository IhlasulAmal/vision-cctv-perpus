/* CCTV Wall — 16 tile/halaman, auto-refresh snapshot 2s, klik untuk perbesar. */
'use strict';

(() => {
  const PAGE_SIZE = 16;
  const state = {
    cameras: [],
    page: 1,
    query: '',
    autoRefresh: true,
    modalCamId: null,
    lastPageKey: '',
  };

  const $ = id => document.getElementById(id);

  function filtered() {
    const q = state.query.toLowerCase();
    return state.cameras.filter(c =>
      !q ||
      c.camera_id.toLowerCase().includes(q) ||
      (c.name || '').toLowerCase().includes(q) ||
      (c.location || '').toLowerCase().includes(q)
    );
  }

  function updateClockBar() {
    const now = new Date();
    if ($('wall-date')) {
      $('wall-date').textContent = now.toLocaleDateString('id-ID', {
        weekday: 'short', day: '2-digit', month: 'short', year: 'numeric',
      });
    }
    if ($('wall-time')) {
      $('wall-time').textContent = now.toLocaleTimeString('id-ID');
    }
  }

  function refreshVisibleTiles() {
    const tick = Date.now();
    document.querySelectorAll('#wall-grid .wall-tile').forEach(tile => {
      const cid = tile.dataset.cid;
      const img = tile.querySelector('.wall-img');
      const off = tile.querySelector('.wall-off');
      if (!img || !off) return;
      img.onload = () => {
        img.classList.remove('hidden');
        off.classList.add('hidden');
      };
      img.onerror = () => {
        off.classList.remove('hidden');
      };
      img.src = `/api/v1/cameras/${encodeURIComponent(cid)}/raw-snapshot?t=${tick}`;
    });

    if (state.modalCamId && $('wm-img')) {
      $('wm-img').src = `/api/v1/cameras/${encodeURIComponent(state.modalCamId)}/raw-snapshot?t=${tick}`;
    }
  }

  function renderPage() {
    const items = filtered();
    const totalPages = Math.max(1, Math.ceil(items.length / PAGE_SIZE));
    if (state.page > totalPages) state.page = totalPages;
    const start = (state.page - 1) * PAGE_SIZE;
    const pageItems = items.slice(start, start + PAGE_SIZE);

    $('wall-count').textContent = `${items.length} kamera`;
    const pgText = `Halaman ${state.page} / ${totalPages}`;
    $('wall-page-label').textContent = pgText;
    $('wall-page-label-2').textContent = pgText;

    ['wall-prev', 'wall-prev-2'].forEach(id => { if ($(id)) $(id).disabled = state.page <= 1; });
    ['wall-next', 'wall-next-2'].forEach(id => { if ($(id)) $(id).disabled = state.page >= totalPages; });

    const key = pageItems.map(c => c.camera_id).join(',');
    if (key !== state.lastPageKey) {
      state.lastPageKey = key;
      $('wall-grid').innerHTML = pageItems.map((cam, i) => `
        <article data-cid="${cam.camera_id}" class="wall-tile group cursor-pointer overflow-hidden rounded-sm border border-stroke bg-white shadow-default transition hover:-translate-y-0.5 hover:border-primary dark:border-strokedark dark:bg-boxdark dark:hover:border-gold">
          <div class="relative flex aspect-video w-full items-center justify-center overflow-hidden bg-slate-950">
            <img class="wall-img hidden h-full w-full object-cover" alt="${cam.name}" />
            <div class="wall-off flex items-center justify-center text-xs font-semibold text-slate-400">Memuat snapshot...</div>
            <span class="absolute left-2 top-2 rounded-sm bg-primarydk/90 px-2 py-0.5 text-xs font-bold text-gold">#${String(start + i + 1).padStart(2, '0')}</span>
          </div>
          <div class="flex items-center justify-between gap-2 px-3 py-2.5">
            <div class="min-w-0">
              <button type="button" data-open="${cam.camera_id}" class="btn-wall-open block max-w-full truncate text-left text-xs font-bold text-black hover:text-primary dark:text-white dark:hover:text-gold">${cam.name}</button>
              <p class="truncate text-xs text-body dark:text-bodydark">${cam.camera_id} · ${cam.location || '-'}</p>
            </div>
            <span class="shrink-0 rounded-sm bg-whiter px-2 py-0.5 text-xs font-semibold uppercase text-body dark:bg-boxdark-2 dark:text-bodydark">${cam.source_type}</span>
          </div>
        </article>
      `).join('') || '<p class="col-span-full py-10 text-center text-xs text-body">Tidak ada kamera.</p>';

      document.querySelectorAll('#wall-grid .wall-tile').forEach(tile => {
        tile.addEventListener('click', () => openModal(tile.dataset.cid));
      });
      document.querySelectorAll('#wall-grid .btn-wall-open').forEach(btn => {
        btn.addEventListener('click', e => {
          e.stopPropagation();
          openModal(btn.dataset.open);
        });
      });
    }
    refreshVisibleTiles();
  }

  function openModal(cid) {
    const cam = state.cameras.find(c => c.camera_id === cid);
    if (!cam) return;
    state.modalCamId = cid;
    $('wm-title').textContent = cam.name;
    $('wm-sub').textContent = `${cam.camera_id} · ${cam.location || '-'} (${cam.source_type.toUpperCase()})`;
    $('wm-cv-link').href = `live.html?camera=${encodeURIComponent(cid)}`;
    $('wm-img').src = `/api/v1/cameras/${encodeURIComponent(cid)}/raw-snapshot?t=${Date.now()}`;
    const modal = $('wall-modal');
    modal.classList.remove('hidden');
    modal.classList.add('flex');
  }

  function closeModal() {
    state.modalCamId = null;
    const modal = $('wall-modal');
    modal.classList.add('hidden');
    modal.classList.remove('flex');
    $('wm-img')?.removeAttribute('src');
  }

  document.addEventListener('DOMContentLoaded', async () => {
    updateClockBar();
    setInterval(updateClockBar, 1000);

    $('wall-search')?.addEventListener('input', e => {
      state.query = e.target.value;
      state.page = 1;
      renderPage();
    });

    const go = delta => { state.page += delta; renderPage(); };
    $('wall-prev')?.addEventListener('click', () => go(-1));
    $('wall-prev-2')?.addEventListener('click', () => go(-1));
    $('wall-next')?.addEventListener('click', () => go(1));
    $('wall-next-2')?.addEventListener('click', () => go(1));

    $('btn-wall-refresh')?.addEventListener('click', refreshVisibleTiles);
    $('btn-wall-auto')?.addEventListener('click', () => {
      state.autoRefresh = !state.autoRefresh;
      const btn = $('btn-wall-auto');
      btn.textContent = state.autoRefresh ? 'Auto-Refresh: ON (2s)' : 'Auto-Refresh: OFF';
      btn.className = state.autoRefresh
        ? 'rounded-sm bg-emerald-600 px-3 py-1.5 text-xs font-bold text-white hover:bg-emerald-700'
        : 'rounded-sm bg-slate-500 px-3 py-1.5 text-xs font-bold text-white hover:bg-slate-600';
    });

    $('btn-wm-close')?.addEventListener('click', closeModal);
    $('wall-modal')?.addEventListener('click', e => { if (e.target.id === 'wall-modal') closeModal(); });
    document.addEventListener('keydown', e => { if (e.key === 'Escape' && state.modalCamId) closeModal(); });

    async function loadWall() {
      const errBox = $('wall-error');
      const errTxt = $('wall-error-text');
      try {
        const data = await VisionApi.get('/cameras');
        if (errBox) { errBox.classList.add('hidden'); errBox.classList.remove('flex'); }
        state.cameras = data.cameras || [];
        renderPage();
      } catch (err) {
        if (errBox && errTxt) {
          errTxt.textContent = `Gagal memuat kamera: ${err.message}`;
          errBox.classList.remove('hidden');
          errBox.classList.add('flex');
        }
      }
    }

    $('btn-wall-retry')?.addEventListener('click', loadWall);
    await loadWall();
    setInterval(() => {
      if (state.autoRefresh) refreshVisibleTiles();
    }, 2000);
  });
})();
