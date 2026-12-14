/* Pengaturan Model Object Detection & CRUD Sumber Kamera (Direct / RTSP / Snapshot). */
'use strict';

(() => {
  const $ = id => document.getElementById(id);
  let cameras = [];

  function toggleSourceFields() {
    const t = $('c-source-type').value;
    $('src-direct-fields').classList.toggle('hidden', t !== 'direct');
    $('src-rtsp-fields').classList.toggle('hidden', t !== 'rtsp');
    $('src-snapshot-fields').classList.toggle('hidden', t !== 'snapshot');
    $('src-auth-fields').classList.toggle('hidden', t === 'direct');
  }

  function setStatus(id, msg, isErr = false) {
    const el = $(id);
    if (!el) return;
    el.textContent = msg;
    el.className = `text-xs font-medium ${isErr ? 'text-rose-500' : 'text-emerald-600 dark:text-emerald-400'}`;
  }

  async function loadSettings() {
    const s = await VisionApi.get('/settings');
    const modelSel = $('s-model');
    modelSel.innerHTML = (s.available_models || ['yolo11n.pt'])
      .map(m => `<option value="${m}">${m}</option>`)
      .join('');
    modelSel.value = s.model || 'yolo11n.pt';
    $('s-device').value = s.device || 'auto';
    $('s-imgsz').value = String(s.imgsz || 640);
    $('s-conf').value = s.confidence ?? 0.35;
    $('s-iou').value = s.iou ?? 0.5;
    $('s-mode').value = s.detection_mode || 'tracking';
    $('s-boxes').checked = s.show_boxes !== false;
    $('s-track-ids').checked = s.show_track_ids !== false;
    $('s-roi').checked = s.show_roi !== false;
    if ($('s-cv-clahe')) $('s-cv-clahe').checked = s.cv_clahe !== false;
    if ($('s-cv-motion')) $('s-cv-motion').checked = s.cv_motion_gate !== false;
    if ($('s-cv-filter')) $('s-cv-filter').checked = s.cv_bbox_filter !== false;
    if ($('s-cv-smooth')) $('s-cv-smooth').checked = s.cv_smoothing !== false;

    const active = new Set(s.target_classes || ['person']);
    const avail = s.available_classes || ['person', 'chair'];
    $('s-classes').innerHTML = avail.map(cls => `
      <label class="flex items-center gap-1.5">
        <input type="checkbox" class="s-cls-cb" value="${cls}" ${active.has(cls) ? 'checked' : ''} />
        <span>${cls}</span>
      </label>
    `).join('');

    const camModelSel = $('c-model');
    if (camModelSel) {
      camModelSel.innerHTML = '<option value="">Ikuti Model Global</option>' +
        (s.available_models || ['yolo11n.pt']).map(m => `<option value="${m}">${m}</option>`).join('');
    }
    const camClassesEl = $('c-classes');
    if (camClassesEl) {
      camClassesEl.innerHTML = avail.map(cls => `
        <label class="flex items-center gap-1.5">
          <input type="checkbox" class="c-cls-cb" value="${cls}" ${cls === 'person' ? 'checked' : ''} />
          <span>${cls}</span>
        </label>
      `).join('');
    }
  }

  function resetCameraForm() {
    $('c-id').value = '';
    $('c-id').readOnly = false;
    $('c-name').value = '';
    $('c-location').value = '';
    $('c-source-type').value = 'direct';
    $('c-device-index').value = '0';
    $('c-rtsp-url').value = '';
    $('c-rtsp-transport').value = 'tcp';
    $('c-snap-url').value = '';
    $('c-snap-interval').value = '2.0';
    $('c-username').value = '';
    $('c-password').value = '';
    $('c-mode').value = 'people_detection';
    if ($('c-model')) $('c-model').value = '';
    if ($('c-conf')) $('c-conf').value = '';
    if ($('c-imgsz')) $('c-imgsz').value = '';
    if ($('c-cv-clahe')) $('c-cv-clahe').checked = true;
    if ($('c-cv-motion')) $('c-cv-motion').checked = true;
    if ($('c-cv-filter')) $('c-cv-filter').checked = true;
    if ($('c-cv-smooth')) $('c-cv-smooth').checked = true;
    $('c-capacity').value = '';
    $('c-enabled').checked = false;
    document.querySelectorAll('.c-cls-cb').forEach(cb => { cb.checked = cb.value === 'person'; });
    toggleSourceFields();
  }

  function fillCameraForm(cam) {
    const src = cam.source_config || {};
    if ($('c-select-camera')) $('c-select-camera').value = cam.camera_id;
    $('c-id').value = cam.camera_id;
    $('c-id').readOnly = true;
    $('c-name').value = cam.name || '';
    $('c-location').value = cam.location || '';
    $('c-source-type').value = cam.source_type || 'direct';
    $('c-device-index').value = src.device_index || '0';
    $('c-rtsp-url').value = src.url || '';
    $('c-rtsp-transport').value = src.transport || 'tcp';
    $('c-snap-url').value = src.url || '';
    $('c-snap-interval').value = src.poll_interval ?? 2.0;
    $('c-username').value = src.username || '';
    $('c-password').value = '';
    $('c-mode').value = cam.detection_mode || 'tracking';
    if ($('c-model')) $('c-model').value = cam.model || '';
    if ($('c-conf')) $('c-conf').value = cam.confidence ?? '';
    if ($('c-imgsz')) $('c-imgsz').value = cam.imgsz ? String(cam.imgsz) : '';
    if ($('c-cv-clahe')) $('c-cv-clahe').checked = cam.cv_clahe !== false;
    if ($('c-cv-motion')) $('c-cv-motion').checked = cam.cv_motion_gate !== false;
    if ($('c-cv-filter')) $('c-cv-filter').checked = cam.cv_bbox_filter !== false;
    if ($('c-cv-smooth')) $('c-cv-smooth').checked = cam.cv_smoothing !== false;
    $('c-capacity').value = cam.capacity || '';
    $('c-enabled').checked = Boolean(cam.enabled);
    const camClasses = new Set(cam.target_classes || ['person']);
    document.querySelectorAll('.c-cls-cb').forEach(cb => { cb.checked = camClasses.has(cb.value); });
    toggleSourceFields();
  }

  function collectCameraPayload() {
    const sourceType = $('c-source-type').value;
    let sourceConfig = {};
    if (sourceType === 'direct') {
      sourceConfig = { device_index: $('c-device-index').value.trim() || '0' };
    } else if (sourceType === 'rtsp') {
      sourceConfig = {
        url: $('c-rtsp-url').value.trim(),
        transport: $('c-rtsp-transport').value,
        username: $('c-username').value.trim(),
        password: $('c-password').value,
      };
    } else {
      sourceConfig = {
        url: $('c-snap-url').value.trim(),
        poll_interval: Number($('c-snap-interval').value || 2.0),
        auth_type: 'basic',
        username: $('c-username').value.trim(),
        password: $('c-password').value,
      };
    }
    const capVal = $('c-capacity').value.trim();
    const confRaw = $('c-conf')?.value.trim() || '';
    const imgszRaw = $('c-imgsz')?.value || '';
    const camClasses = Array.from(document.querySelectorAll('.c-cls-cb:checked')).map(cb => cb.value);
    return {
      camera_id: $('c-id').value.trim(),
      name: $('c-name').value.trim(),
      location: $('c-location').value.trim(),
      source_type: sourceType,
      source_config: sourceConfig,
      model: $('c-model')?.value || '',
      confidence: confRaw ? Number(confRaw) : null,
      imgsz: imgszRaw ? Number(imgszRaw) : null,
      cv_clahe: $('c-cv-clahe')?.checked ?? true,
      cv_motion_gate: $('c-cv-motion')?.checked ?? true,
      cv_bbox_filter: $('c-cv-filter')?.checked ?? true,
      cv_smoothing: $('c-cv-smooth')?.checked ?? true,
      detection_mode: $('c-mode').value,
      target_classes: camClasses.length ? camClasses : ['person'],
      capacity: capVal ? Number(capVal) : null,
      enabled: $('c-enabled').checked,
    };
  }

  let tableQuery = '';
  let tablePage = 1;
  const TABLE_PAGE_SIZE = 12;

  function renderCameraTable() {
    const body = $('cameras-table-body');
    if (!body) return;
    const q = tableQuery.trim().toLowerCase();
    const filtered = cameras.filter(c =>
      !q ||
      c.camera_id.toLowerCase().includes(q) ||
      (c.name || '').toLowerCase().includes(q) ||
      (c.location || '').toLowerCase().includes(q)
    );
    const totalPages = Math.max(1, Math.ceil(filtered.length / TABLE_PAGE_SIZE));
    if (tablePage > totalPages) tablePage = totalPages;
    const start = (tablePage - 1) * TABLE_PAGE_SIZE;
    const pageItems = filtered.slice(start, start + TABLE_PAGE_SIZE);

    if ($('c-page-label')) $('c-page-label').textContent = `Hal ${tablePage} / ${totalPages} (${filtered.length})`;
    if ($('c-page-prev')) $('c-page-prev').disabled = tablePage <= 1;
    if ($('c-page-next')) $('c-page-next').disabled = tablePage >= totalPages;

    body.innerHTML = pageItems.map(c => {
      const rt = c.runtime || {};
      const statusText = rt.connected ? 'Live' : rt.running ? 'Menunggu' : c.enabled ? 'Aktif (Idle)' : 'Nonaktif';
      return `
        <tr>
          <td class="py-2 pr-2">
            <div class="font-semibold text-slate-900 dark:text-white">${c.name}</div>
            <div class="text-xs text-body dark:text-bodydark">${c.camera_id} · ${c.location || '-'}</div>
          </td>
          <td class="py-2 px-2 uppercase">${c.source_type}</td>
          <td class="py-2 px-2">${c.detection_mode}</td>
          <td class="py-2 px-2">${statusText}</td>
          <td class="py-2 pl-2 text-right whitespace-nowrap">
            <button type="button" data-edit="${c.camera_id}" class="mr-1 inline-flex min-h-[44px] items-center rounded-sm border border-stroke px-3 py-2 text-xs font-semibold text-primary hover:bg-whiter dark:border-strokedark dark:text-gold dark:hover:bg-boxdark-2">Edit</button>
            <button type="button" data-del="${c.camera_id}" class="inline-flex min-h-[44px] items-center rounded-sm border border-rose-200 px-3 py-2 text-xs font-semibold text-rose-600 hover:bg-rose-50 dark:border-rose-500/30 dark:text-rose-400 dark:hover:bg-rose-500/10">Hapus</button>
          </td>
        </tr>
      `;
    }).join('') || '<tr><td colspan="5" class="py-4 text-center text-body">Belum ada kamera yang cocok</td></tr>';

    body.querySelectorAll('[data-edit]').forEach(btn => {
      btn.addEventListener('click', () => {
        const cam = cameras.find(x => x.camera_id === btn.dataset.edit);
        if (cam) {
          fillCameraForm(cam);
          $('camera-form')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
        }
      });
    });
    body.querySelectorAll('[data-del]').forEach(btn => {
      btn.addEventListener('click', async () => {
        const cid = btn.dataset.del;
        if (btn.dataset.confirm !== '1') {
          btn.dataset.confirm = '1';
          btn.textContent = 'Yakin?';
          btn.classList.add('bg-rose-600', 'text-white', 'border-rose-600');
          setTimeout(() => {
            if (btn.isConnected && btn.dataset.confirm === '1') {
              btn.dataset.confirm = '';
              btn.textContent = 'Hapus';
              btn.classList.remove('bg-rose-600', 'text-white', 'border-rose-600');
            }
          }, 3500);
          return;
        }
        await VisionApi.del(`/cameras/${encodeURIComponent(cid)}`);
        setStatus('c-status', `Kamera ${cid} dihapus.`);
        loadCameras();
      });
    });
  }

  async function loadCameras() {
    const data = await VisionApi.get('/cameras');
    cameras = data.cameras || [];
    const sel = $('c-select-camera');
    if (sel) {
      sel.innerHTML = '<option value="">-- Pilih Kamera untuk Diedit --</option>' +
        cameras.map((c, idx) => `<option value="${c.camera_id}">#${String(idx + 1).padStart(2, '0')} · ${c.name} (${c.camera_id})</option>`).join('');
    }
    renderCameraTable();
  }

  document.addEventListener('DOMContentLoaded', async () => {
    $('c-source-type').addEventListener('change', toggleSourceFields);
    $('btn-new-camera').addEventListener('click', resetCameraForm);
    $('c-select-camera')?.addEventListener('change', e => {
      const cam = cameras.find(x => x.camera_id === e.target.value);
      if (cam) fillCameraForm(cam);
    });
    $('c-table-search')?.addEventListener('input', e => {
      tableQuery = e.target.value;
      tablePage = 1;
      renderCameraTable();
    });
    $('c-page-prev')?.addEventListener('click', () => {
      if (tablePage > 1) { tablePage -= 1; renderCameraTable(); }
    });
    $('c-page-next')?.addEventListener('click', () => {
      tablePage += 1;
      renderCameraTable();
    });
    document.querySelectorAll('.cam-preset').forEach(btn => {
      btn.addEventListener('click', () => {
        const presets = {
          parkiran: ['person', 'motorcycle', 'car', 'bicycle'],
          ruang_baca: ['person', 'chair', 'backpack', 'handbag', 'laptop', 'bottle'],
          outdoor: ['person', 'cat', 'dog', 'bottle'],
        };
        const chosen = new Set(presets[btn.dataset.preset] || ['person']);
        document.querySelectorAll('.c-cls-cb').forEach(cb => { cb.checked = chosen.has(cb.value); });
      });
    });
    toggleSourceFields();

    $('model-settings-form').addEventListener('submit', async e => {
      e.preventDefault();
      const targetClasses = Array.from(document.querySelectorAll('.s-cls-cb:checked')).map(cb => cb.value);
      try {
        await VisionApi.put('/settings', {
          model: $('s-model').value,
          device: $('s-device').value,
          imgsz: Number($('s-imgsz').value),
          confidence: Number($('s-conf').value),
          iou: Number($('s-iou').value),
          detection_mode: $('s-mode').value,
          target_classes: targetClasses,
          show_boxes: $('s-boxes').checked,
          show_track_ids: $('s-track-ids').checked,
          show_roi: $('s-roi').checked,
          cv_clahe: $('s-cv-clahe')?.checked ?? true,
          cv_motion_gate: $('s-cv-motion')?.checked ?? true,
          cv_bbox_filter: $('s-cv-filter')?.checked ?? true,
          cv_smoothing: $('s-cv-smooth')?.checked ?? true,
        });
        setStatus('s-status', 'Pengaturan model berhasil disimpan.');
      } catch (err) {
        setStatus('s-status', err.message, true);
      }
    });

    $('camera-form').addEventListener('submit', async e => {
      e.preventDefault();
      try {
        const payload = collectCameraPayload();
        await VisionApi.post('/cameras', payload);
        setStatus('c-status', `Kamera ${payload.camera_id} berhasil disimpan.`);
        await loadCameras();
      } catch (err) {
        setStatus('c-status', err.message, true);
      }
    });

    $('btn-test-cam').addEventListener('click', async () => {
      const payload = collectCameraPayload();
      if (!payload.camera_id) {
        setStatus('c-status', 'Isi Camera ID terlebih dahulu.', true);
        return;
      }
      setStatus('c-status', 'Menguji koneksi sumber kamera...');
      try {
        const res = await VisionApi.post(`/cameras/${encodeURIComponent(payload.camera_id)}/test`, payload);
        setStatus('c-status', res.message, !res.ok);
      } catch (err) {
        setStatus('c-status', err.message, true);
      }
    });

    await Promise.all([loadSettings(), loadCameras()]);
    const editId = new URLSearchParams(location.search).get('edit');
    if (editId) {
      const cam = cameras.find(x => x.camera_id === editId);
      if (cam) fillCameraForm(cam);
    }
  });
})();
