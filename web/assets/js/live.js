/* Live Monitoring: Hero Panel + Number Slider + Optimized Card Grid + Enlarge Modal. */
'use strict';

(() => {
  const state = {
    cameras: [],
    globalSettings: {},
    selectedId: new URLSearchParams(location.search).get('camera') || null,
    editingCameraId: null,
    filter: 'all',
    query: '',
    streamingId: null,
    modalOpen: false,
    lastSliderKey: '',
    lastGridKey: '',
  };

  const $ = id => document.getElementById(id);
  const padNum = n => String(n).padStart(2, '0');

  function showActionMsg(msg, isError = false) {
    const el = $('sel-action-msg');
    if (!el) return;
    el.textContent = msg;
    el.className = `mx-5 mt-3 rounded-sm px-3 py-2 text-xs font-medium ${
      isError ? 'bg-rose-100 text-rose-700 dark:bg-rose-500/20 dark:text-rose-300' : 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300'
    }`;
  }

  function selectCamera(cameraId, { scrollToHero = false } = {}) {
    state.selectedId = cameraId;
    syncSliderState();
    renderHero();
    syncGridState();
    if (scrollToHero) {
      $('hero-camera')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  }

  function renderNumberSlider() {
    const slider = $('number-slider');
    if (!slider) return;
    const key = state.cameras.map(c => c.camera_id).join(',');
    if (key !== state.lastSliderKey) {
      state.lastSliderKey = key;
      slider.innerHTML = state.cameras.map((cam, idx) => `
        <button type="button" data-cid="${cam.camera_id}" title="${cam.name} (${cam.camera_id})"
          class="slider-num relative flex h-11 min-w-[44px] shrink-0 items-center justify-center rounded-sm px-2.5 text-sm font-bold transition">
          <span>${padNum(idx + 1)}</span>
          <span class="slider-dot absolute right-1 top-1 h-1.5 w-1.5 rounded-full bg-slate-400"></span>
        </button>
      `).join('');
      slider.querySelectorAll('.slider-num').forEach(btn => {
        btn.addEventListener('click', () => selectCamera(btn.dataset.cid));
      });
    }
    syncSliderState();
  }

  function syncSliderState() {
    const slider = $('number-slider');
    if (!slider) return;
    const byId = new Map(state.cameras.map(c => [c.camera_id, c]));
    slider.querySelectorAll('.slider-num').forEach(btn => {
      const cam = byId.get(btn.dataset.cid);
      const rt = cam?.runtime || {};
      const active = btn.dataset.cid === state.selectedId;
      btn.className = `slider-num relative flex h-11 min-w-[44px] shrink-0 items-center justify-center rounded-sm px-2.5 text-sm font-bold transition ${
        active
          ? 'bg-primary text-white shadow ring-2 ring-gold dark:bg-gold dark:text-primarydk'
          : 'border border-stroke bg-whiter text-slate-700 hover:border-primary hover:text-primary dark:border-strokedark dark:bg-boxdark-2 dark:text-bodydark dark:hover:border-gold dark:hover:text-gold'
      }`;
      const dot = btn.querySelector('.slider-dot');
      if (dot) {
        dot.className = `slider-dot absolute right-1 top-1 h-1.5 w-1.5 rounded-full ${
          rt.connected ? 'bg-emerald-400' : rt.running ? 'bg-amber-400' : 'bg-slate-400'
        }`;
      }
    });
  }

  function renderHero() {
    const idx = state.cameras.findIndex(c => c.camera_id === state.selectedId);
    const cam = idx >= 0 ? state.cameras[idx] : state.cameras[0];
    if (!cam) return;
    const displayIdx = idx >= 0 ? idx + 1 : 1;
    state.selectedId = cam.camera_id;
    const rt = cam.runtime || {};

    $('sel-number').textContent = padNum(displayIdx);
    $('sel-id-pill').textContent = cam.camera_id;
    $('sel-name').textContent = cam.name;
    $('sel-location').textContent = `${cam.location || '-'}${rt.error ? ` · Error: ${rt.error}` : ''}`;

    const statusPill = $('sel-status-pill');
    if (rt.connected) {
      statusPill.textContent = 'LIVE';
      statusPill.className = 'rounded-sm bg-emerald-100 px-2 py-0.5 text-xs font-bold text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300';
    } else if (rt.running) {
      statusPill.textContent = 'Menunggu Frame';
      statusPill.className = 'rounded-sm bg-amber-100 px-2 py-0.5 text-xs font-bold text-amber-700 dark:bg-amber-500/20 dark:text-amber-300';
    } else {
      statusPill.textContent = 'Berhenti';
      statusPill.className = 'rounded-sm bg-whiter px-2 py-0.5 text-xs font-bold text-body dark:bg-boxdark-2 dark:text-bodydark';
    }

    $('sel-source-badge').textContent = `Sumber: ${cam.source_type.toUpperCase()}`;
    $('sel-mode-badge').textContent = `Mode: ${cam.detection_mode}`;

    $('m-person').textContent = rt.person_count ?? 0;
    $('m-total').textContent = rt.total_objects ?? 0;
    $('m-flow').textContent = `${rt.count_in ?? 0}/${rt.count_out ?? 0}`;
    $('m-perf').textContent = rt.fps ?? 0;

    const classes = Object.entries(rt.object_counts || {});
    $('m-classes').innerHTML = classes.length
      ? classes.map(([k, v]) => `<span class="rounded-sm bg-whiter px-2 py-0.5 font-semibold text-primary dark:bg-boxdark-2 dark:text-gold">${k}: ${v}</span>`).join('')
      : '<span class="text-body">Belum ada objek</span>';

    const img = $('sel-stream-img');
    const ph = $('sel-placeholder');
    const streamUrl = `/api/v1/cameras/${encodeURIComponent(cam.camera_id)}/stream`;

    if (rt.running) {
      if (state.streamingId !== cam.camera_id) {
        state.streamingId = cam.camera_id;
        img.src = `${streamUrl}?t=${Date.now()}`;
      }
      img.classList.remove('hidden');
      ph.classList.add('hidden');
    } else {
      state.streamingId = null;
      img.removeAttribute('src');
      img.classList.add('hidden');
      ph.classList.remove('hidden');
    }

    if (state.modalOpen) {
      $('modal-number').textContent = padNum(displayIdx);
      $('modal-title').textContent = `${cam.name} (${cam.camera_id})`;
      $('modal-metrics').textContent = `Orang: ${rt.person_count ?? 0} · Objek: ${rt.total_objects ?? 0} · FPS: ${rt.fps ?? 0}`;
      const mImg = $('modal-stream-img');
      const mPh = $('modal-placeholder');
      if (rt.running) {
        if (!mImg.getAttribute('src') || !mImg.getAttribute('src').includes(encodeURIComponent(cam.camera_id))) {
          mImg.src = `${streamUrl}?modal=1&t=${Date.now()}`;
        }
        mImg.classList.remove('hidden');
        mPh.classList.add('hidden');
      } else {
        mImg.removeAttribute('src');
        mImg.classList.add('hidden');
        mPh.classList.remove('hidden');
      }
    }
  }

  function visibleCameras() {
    const q = state.query.toLowerCase();
    return state.cameras
      .map((cam, index) => ({ cam, num: index + 1 }))
      .filter(({ cam }) => {
        const rt = cam.runtime || {};
        const matchFilter =
          state.filter === 'all' ||
          (state.filter === 'running' && rt.running) ||
          cam.source_type === state.filter;
        const matchQuery =
          !q ||
          cam.camera_id.toLowerCase().includes(q) ||
          (cam.name || '').toLowerCase().includes(q) ||
          (cam.location || '').toLowerCase().includes(q);
        return matchFilter && matchQuery;
      });
  }

  function renderGrid() {
    const grid = $('camera-grid');
    if (!grid) return;
    const visible = visibleCameras();
    $('cam-count-badge').textContent = visible.length;

    const key = visible.map(({ cam }) => cam.camera_id).join(',');
    if (key !== state.lastGridKey) {
      state.lastGridKey = key;
      grid.innerHTML = visible.map(({ cam, num }) => `
        <article data-cid="${cam.camera_id}"
          class="cam-card group cursor-pointer overflow-hidden rounded-sm border bg-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-default dark:bg-boxdark">
          <div class="relative flex aspect-video w-full items-center justify-center overflow-hidden bg-slate-900">
            <img class="card-thumb hidden h-full w-full object-cover" alt="${cam.name}" />
            <div class="card-ph flex flex-col items-center justify-center text-slate-400">
              <svg aria-hidden="true" width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M23 7l-7 5 7 5V7z"/><rect x="1" y="5" width="15" height="14" rx="2"/></svg>
              <span class="mt-1 text-xs">Klik untuk fokus &amp; deteksi</span>
            </div>
            <span class="absolute left-2.5 top-2.5 rounded-sm bg-primarydk/90 px-2 py-0.5 text-xs font-black text-gold">#${padNum(num)}</span>
            <span class="card-badge absolute right-2.5 top-2.5 rounded-sm px-2 py-0.5 text-xs font-bold">IDLE</span>
          </div>
          <div class="p-4">
            <div class="flex items-center justify-between gap-2 text-xs font-semibold uppercase text-body dark:text-bodydark">
              <span class="truncate">${cam.source_type} · ${cam.detection_mode}</span>
              <span class="shrink-0">${cam.camera_id}</span>
            </div>
            <h3 class="mt-1 truncate text-sm font-bold text-slate-900 group-hover:text-primary dark:text-white dark:group-hover:text-gold">${cam.name}</h3>
            <p class="truncate text-xs text-body dark:text-bodydark">${cam.location || '-'}</p>
            <div class="mt-3 flex items-center justify-between border-t border-stroke pt-2.5 text-xs dark:border-strokedark">
              <span class="card-counts">Orang: <strong>0</strong> · Objek: <strong>0</strong></span>
              <div class="flex items-center gap-2">
                <button type="button" data-cfg="${cam.camera_id}" aria-label="Pengaturan kamera ${cam.name}" title="Pengaturan Kamera Ini"
                  class="btn-card-cfg flex min-h-[44px] min-w-[44px] items-center justify-center rounded-sm border border-stroke text-body hover:border-primary hover:text-primary dark:border-strokedark dark:hover:border-gold dark:hover:text-gold">
                  <svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
                </button>
                <button type="button" data-focus="${cam.camera_id}" class="btn-card-focus min-h-[44px] px-2 font-semibold text-primary hover:underline dark:text-gold">Tampilkan</button>
              </div>
            </div>
          </div>
        </article>
      `).join('') || '<p class="col-span-full py-10 text-center text-xs text-body">Tidak ada kamera yang cocok dengan filter.</p>';

      grid.querySelectorAll('.cam-card').forEach(card => {
        card.addEventListener('click', () => selectCamera(card.dataset.cid, { scrollToHero: true }));
      });
      grid.querySelectorAll('.btn-card-focus').forEach(btn => {
        btn.addEventListener('click', e => {
          e.stopPropagation();
          selectCamera(btn.dataset.focus, { scrollToHero: true });
        });
      });
      grid.querySelectorAll('.btn-card-cfg').forEach(btn => {
        btn.addEventListener('click', e => {
          e.stopPropagation();
          openConfigModal(btn.dataset.cfg);
        });
      });
    }
    syncGridState();
  }

  function syncGridState() {
    const grid = $('camera-grid');
    if (!grid) return;
    const byId = new Map(state.cameras.map(c => [c.camera_id, c]));
    const tick = Date.now();
    grid.querySelectorAll('.cam-card').forEach(card => {
      const cam = byId.get(card.dataset.cid);
      if (!cam) return;
      const rt = cam.runtime || {};
      const active = cam.camera_id === state.selectedId;
      card.className = `cam-card group cursor-pointer overflow-hidden rounded-sm border bg-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-default dark:bg-boxdark ${
        active ? 'border-primary ring-2 ring-gold dark:border-gold' : 'border-stroke dark:border-strokedark'
      }`;

      const badge = card.querySelector('.card-badge');
      if (badge) {
        badge.textContent = rt.connected ? 'LIVE' : rt.running ? 'WAIT' : 'IDLE';
        badge.className = `card-badge absolute right-2.5 top-2.5 rounded-sm px-2 py-0.5 text-xs font-bold ${
          rt.connected ? 'bg-emerald-500 text-white' : rt.running ? 'bg-amber-400 text-primarydk' : 'bg-slate-700/80 text-slate-200'
        }`;
      }

      const countsEl = card.querySelector('.card-counts');
      if (countsEl) {
        const people = rt.connected ? rt.person_count : (cam.latest_event?.person_count ?? 0);
        const total = rt.connected ? rt.total_objects : (cam.latest_event?.total_objects ?? 0);
        countsEl.innerHTML = `Orang: <strong class="text-slate-900 dark:text-white">${people}</strong> · Objek: <strong>${total}</strong>`;
      }

      const thumb = card.querySelector('.card-thumb');
      const ph = card.querySelector('.card-ph');
      if (thumb && ph) {
        if (rt.connected) {
          thumb.src = `/api/v1/cameras/${encodeURIComponent(cam.camera_id)}/snapshot?t=${tick}`;
          thumb.classList.remove('hidden');
          ph.classList.add('hidden');
        } else {
          thumb.removeAttribute('src');
          thumb.classList.add('hidden');
          ph.classList.remove('hidden');
        }
      }
    });
  }

  function openModal() {
    state.modalOpen = true;
    const modal = $('enlarge-modal');
    modal.classList.remove('hidden');
    modal.classList.add('flex');
    renderHero();
  }

  function closeModal() {
    state.modalOpen = false;
    const modal = $('enlarge-modal');
    modal.classList.add('hidden');
    modal.classList.remove('flex');
    $('modal-stream-img')?.removeAttribute('src');
  }

  async function openConfigModal(cameraId) {
    const cam = state.cameras.find(c => c.camera_id === cameraId);
    if (!cam) return;
    if (!state.globalSettings.available_models) {
      state.globalSettings = await VisionApi.get('/settings').catch(() => ({}));
    }
    const g = state.globalSettings;
    state.editingCameraId = cameraId;

    $('cfg-title').textContent = `Pengaturan: ${cam.name}`;
    $('cfg-subtitle').textContent = `${cam.camera_id} · ${cam.location || '-'} (${cam.source_type.toUpperCase()})`;
    $('cfg-full-link').href = `settings.html?edit=${encodeURIComponent(cameraId)}`;

    const models = g.available_models || ['yolo11n.pt', 'yolo26n.pt'];
    $('cfg-model').innerHTML = `<option value="">Ikuti Global (${g.model || 'yolo11n.pt'})</option>` +
      models.map(m => `<option value="${m}">${m}</option>`).join('');
    $('cfg-model').value = cam.model || '';
    $('cfg-mode').value = cam.detection_mode || g.detection_mode || 'tracking';
    $('cfg-conf').value = cam.confidence ?? '';
    $('cfg-imgsz').value = cam.imgsz ? String(cam.imgsz) : '';
    $('cfg-capacity').value = cam.capacity ?? '';
    $('cfg-device').value = cam.device || '';

    $('cfg-clahe').checked = cam.cv_clahe ?? (g.cv_clahe !== false);
    $('cfg-motion').checked = cam.cv_motion_gate ?? (g.cv_motion_gate !== false);
    $('cfg-filter').checked = cam.cv_bbox_filter ?? (g.cv_bbox_filter !== false);
    $('cfg-smooth').checked = cam.cv_smoothing ?? (g.cv_smoothing !== false);

    const avail = g.available_classes || ['person', 'chair', 'motorcycle', 'car', 'backpack', 'bottle', 'cat'];
    const active = new Set(cam.target_classes || ['person']);
    $('cfg-classes').innerHTML = avail.map(cls => `
      <label class="flex items-center gap-1.5">
        <input type="checkbox" class="cfg-cls-cb" value="${cls}" ${active.has(cls) ? 'checked' : ''} />
        <span>${cls}</span>
      </label>
    `).join('');

    $('cfg-status').textContent = '';
    const modal = $('cfg-modal');
    modal.classList.remove('hidden');
    modal.classList.add('flex');
  }

  function closeConfigModal() {
    state.editingCameraId = null;
    const modal = $('cfg-modal');
    modal.classList.add('hidden');
    modal.classList.remove('flex');
  }

  async function refresh() {
    const errBox = $('live-error');
    const errTxt = $('live-error-text');
    try {
      const data = await VisionApi.get('/cameras');
      if (errBox) { errBox.classList.add('hidden'); errBox.classList.remove('flex'); }
      state.cameras = data.cameras || [];
      if (!state.selectedId && state.cameras.length) {
        state.selectedId = state.cameras[0].camera_id;
      }
      renderNumberSlider();
      renderHero();
      renderGrid();
    } catch (err) {
      if (errBox && errTxt) {
        errTxt.textContent = `Gagal memuat kamera: ${err.message}`;
        errBox.classList.remove('hidden');
        errBox.classList.add('flex');
      }
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    $('slider-prev')?.addEventListener('click', () => $('number-slider')?.scrollBy({ left: -240, behavior: 'smooth' }));
    $('slider-next')?.addEventListener('click', () => $('number-slider')?.scrollBy({ left: 240, behavior: 'smooth' }));

    $('cam-search')?.addEventListener('input', e => {
      state.query = e.target.value;
      const jump = $('live-jump-input');
      if (jump && jump.value !== e.target.value) jump.value = e.target.value;
      renderGrid();
    });

    $('live-jump-input')?.addEventListener('input', e => {
      const val = e.target.value.trim();
      if (/^#?\d+$/.test(val)) {
        const idx = parseInt(val.replace('#', ''), 10) - 1;
        if (idx >= 0 && idx < state.cameras.length) {
          selectCamera(state.cameras[idx].camera_id);
          const btn = $('number-slider')?.querySelector(`[data-cid="${state.cameras[idx].camera_id}"]`);
          btn?.scrollIntoView({ behavior: 'smooth', inline: 'center', block: 'nearest' });
        }
        return;
      }
      state.query = val;
      const topSearch = $('cam-search');
      if (topSearch && topSearch.value !== val) topSearch.value = val;
      renderGrid();
    });

    document.querySelectorAll('.cam-filter').forEach(btn => {
      btn.addEventListener('click', () => {
        state.filter = btn.dataset.filter;
        document.querySelectorAll('.cam-filter').forEach(b => {
          const active = b.dataset.filter === state.filter;
          b.className = active
            ? 'cam-filter min-h-[44px] rounded-sm bg-primary px-3 py-2 text-xs font-bold text-white dark:bg-gold dark:text-primarydk'
            : 'cam-filter min-h-[44px] rounded-sm px-3 py-2 text-xs font-bold text-body transition hover:text-primary dark:hover:text-gold';
        });
        renderGrid();
      });
    });

    $('btn-cam-test')?.addEventListener('click', async () => {
      if (!state.selectedId) return;
      showActionMsg('Menguji koneksi kamera...');
      try {
        const res = await VisionApi.post(`/cameras/${encodeURIComponent(state.selectedId)}/test`, {});
        showActionMsg(res.message, !res.ok);
      } catch (err) {
        showActionMsg(err.message, true);
      }
    });

    $('btn-cam-start')?.addEventListener('click', async () => {
      if (!state.selectedId) return;
      try {
        await VisionApi.post(`/cameras/${encodeURIComponent(state.selectedId)}/start`, {});
        state.streamingId = null;
        showActionMsg('Deteksi kamera dimulai.');
        await refresh();
      } catch (err) {
        showActionMsg(err.message, true);
      }
    });

    $('btn-cam-stop')?.addEventListener('click', async () => {
      if (!state.selectedId) return;
      try {
        await VisionApi.post(`/cameras/${encodeURIComponent(state.selectedId)}/stop`, {});
        state.streamingId = null;
        showActionMsg('Deteksi kamera dihentikan.');
        await refresh();
      } catch (err) {
        showActionMsg(err.message, true);
      }
    });

    $('btn-cam-config')?.addEventListener('click', () => {
      if (state.selectedId) openConfigModal(state.selectedId);
    });
    $('btn-close-cfg')?.addEventListener('click', closeConfigModal);
    $('cfg-modal')?.addEventListener('click', e => {
      if (e.target.id === 'cfg-modal') closeConfigModal();
    });
    document.querySelectorAll('.cfg-preset').forEach(btn => {
      btn.addEventListener('click', () => {
        const presets = {
          parkiran: ['person', 'motorcycle', 'car', 'bicycle'],
          ruang_baca: ['person', 'chair', 'backpack', 'handbag', 'laptop', 'bottle'],
          outdoor: ['person', 'cat', 'dog', 'bottle'],
        };
        const chosen = new Set(presets[btn.dataset.preset] || ['person']);
        document.querySelectorAll('.cfg-cls-cb').forEach(cb => { cb.checked = chosen.has(cb.value); });
      });
    });
    $('cfg-form')?.addEventListener('submit', async e => {
      e.preventDefault();
      const cam = state.cameras.find(c => c.camera_id === state.editingCameraId);
      if (!cam) return;
      const classes = Array.from(document.querySelectorAll('.cfg-cls-cb:checked')).map(cb => cb.value);
      const confRaw = $('cfg-conf').value.trim();
      const imgszRaw = $('cfg-imgsz').value;
      const capRaw = $('cfg-capacity').value.trim();
      try {
        await VisionApi.post('/cameras', {
          ...cam,
          model: $('cfg-model').value,
          detection_mode: $('cfg-mode').value,
          confidence: confRaw ? Number(confRaw) : null,
          imgsz: imgszRaw ? Number(imgszRaw) : null,
          device: $('cfg-device').value,
          capacity: capRaw ? Number(capRaw) : null,
          cv_clahe: $('cfg-clahe').checked,
          cv_motion_gate: $('cfg-motion').checked,
          cv_bbox_filter: $('cfg-filter').checked,
          cv_smoothing: $('cfg-smooth').checked,
          target_classes: classes.length ? classes : ['person'],
        });
        $('cfg-status').textContent = 'Tersimpan!';
        $('cfg-status').className = 'font-medium text-emerald-600 dark:text-emerald-400';
        await refresh();
        setTimeout(closeConfigModal, 500);
      } catch (err) {
        $('cfg-status').textContent = err.message;
        $('cfg-status').className = 'font-medium text-rose-500';
      }
    });

    $('btn-cam-enlarge')?.addEventListener('click', openModal);
    $('btn-close-modal')?.addEventListener('click', closeModal);
    $('enlarge-modal')?.addEventListener('click', e => {
      if (e.target.id === 'enlarge-modal') closeModal();
    });
    document.addEventListener('keydown', e => {
      if (e.key === 'Escape') {
        if (state.modalOpen) closeModal();
        if (state.editingCameraId) closeConfigModal();
      }
    });

    $('btn-live-retry')?.addEventListener('click', refresh);
    refresh();
    setInterval(refresh, 3000);
  });
})();
