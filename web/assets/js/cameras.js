/* Daftar CCTV Tanpa Computer Vision (katalog & preview mentah on-demand). */
'use strict';

(() => {
  let cameras = [];
  let query = '';

  function loadRawPreview(card) {
    const cid = card.dataset.cid;
    const img = card.querySelector('.raw-thumb');
    const ph = card.querySelector('.raw-ph');
    if (!img || !ph) return;
    ph.textContent = 'Memuat preview...';
    img.onload = () => {
      img.classList.remove('hidden');
      ph.classList.add('hidden');
    };
    img.onerror = () => {
      img.classList.add('hidden');
      ph.classList.remove('hidden');
      ph.textContent = 'Preview tidak tersedia';
    };
    img.src = `/api/v1/cameras/${encodeURIComponent(cid)}/raw-snapshot?t=${Date.now()}`;
  }

  function render() {
    const grid = document.getElementById('raw-camera-grid');
    const q = query.toLowerCase();
    const visible = cameras.filter(c =>
      !q ||
      c.camera_id.toLowerCase().includes(q) ||
      (c.name || '').toLowerCase().includes(q) ||
      (c.location || '').toLowerCase().includes(q)
    );
    document.getElementById('raw-count').textContent = visible.length;
    grid.innerHTML = visible.map((c, idx) => `
      <article data-cid="${c.camera_id}" class="raw-card overflow-hidden rounded-sm border border-stroke bg-white shadow-default dark:border-strokedark dark:bg-boxdark">
        <div class="relative flex aspect-video w-full items-center justify-center overflow-hidden bg-slate-900">
          <img class="raw-thumb hidden h-full w-full object-cover" alt="${c.name}" />
          <span class="raw-ph text-xs text-slate-400">Preview belum dimuat (Tanpa CV)</span>
          <span class="absolute left-2.5 top-2.5 rounded-sm bg-primarydk/90 px-2 py-0.5 text-xs font-bold text-gold">#${String(idx + 1).padStart(2, '0')}</span>
          <span class="absolute right-2.5 top-2.5 rounded-sm bg-slate-800/85 px-2 py-0.5 text-xs font-semibold uppercase text-slate-200">${c.source_type}</span>
        </div>
        <div class="p-4">
          <h3 class="truncate text-sm font-bold text-black dark:text-white">${c.name}</h3>
          <p class="truncate text-xs text-body dark:text-bodydark">${c.camera_id} · ${c.location || '-'}</p>
          <div class="mt-3 flex items-center justify-between border-t border-stroke pt-2.5 text-xs dark:border-strokedark">
            <button type="button" class="btn-raw-preview inline-flex min-h-[44px] items-center font-semibold text-primary hover:underline dark:text-gold">Muat Preview</button>
            <a href="live.html?camera=${encodeURIComponent(c.camera_id)}" class="inline-flex min-h-[44px] items-center font-semibold text-body hover:text-primary dark:hover:text-gold">Analisis CV &rarr;</a>
          </div>
        </div>
      </article>
    `).join('') || '<p class="col-span-full py-10 text-center text-xs text-body">Belum ada kamera.</p>';

    grid.querySelectorAll('.raw-card').forEach(card => {
      card.querySelector('.btn-raw-preview')?.addEventListener('click', () => loadRawPreview(card));
    });
  }

  async function loadCameras() {
    const errBox = document.getElementById('cameras-error');
    const errText = document.getElementById('cameras-error-text');
    try {
      if (errBox) {
        errBox.classList.add('hidden');
        errBox.classList.remove('flex');
      }
      const data = await VisionApi.get('/cameras');
      cameras = data.cameras || [];
      render();
    } catch (err) {
      if (errBox) {
        if (errText) errText.textContent = `Gagal memuat daftar kamera: ${err?.message || 'kesalahan jaringan'}`;
        errBox.classList.remove('hidden');
        errBox.classList.add('flex');
      }
    }
  }

  document.addEventListener('DOMContentLoaded', async () => {
    document.getElementById('raw-search')?.addEventListener('input', e => {
      query = e.target.value;
      render();
    });
    document.getElementById('btn-load-previews')?.addEventListener('click', () => {
      Array.from(document.querySelectorAll('.raw-card')).slice(0, 6).forEach(loadRawPreview);
    });
    document.getElementById('btn-cameras-retry')?.addEventListener('click', loadCameras);
    await loadCameras();
  });
})();
