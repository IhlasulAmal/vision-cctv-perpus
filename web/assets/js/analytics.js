/* Analisis Umum: agregasi SQLite, grafik tren & distribusi kelas objek, serta export CSV. */
'use strict';

(() => {
  let trendChart = null;
  let classChart = null;
  let lastEvents = [];

  function renderTrend(series) {
    const el = document.getElementById('chart-trend');
    if (!el || typeof ApexCharts === 'undefined') return;
    const isDark = document.documentElement.classList.contains('dark');
    const options = {
      chart: { type: 'line', height: 290, toolbar: { show: false }, background: 'transparent' },
      theme: { mode: isDark ? 'dark' : 'light' },
      colors: ['#0B457F', '#FFD42B'],
      stroke: { curve: 'smooth', width: 2.5 },
      series: [
        { name: 'Rata-rata Orang', data: series.map(s => s.avg_person ?? 0) },
        { name: 'Rata-rata Total Objek', data: series.map(s => s.avg_objects ?? 0) },
      ],
      xaxis: { categories: series.map(s => (s.bucket || '').slice(11, 16) || s.bucket) },
      yaxis: { min: 0, forceNiceScale: true },
      noData: { text: 'Belum ada data historis' },
    };
    if (trendChart) trendChart.updateOptions(options);
    else {
      trendChart = new ApexCharts(el, options);
      trendChart.render();
    }
  }

  function renderClasses(totals) {
    const el = document.getElementById('chart-classes');
    if (!el || typeof ApexCharts === 'undefined') return;
    const labels = Object.keys(totals || {});
    const values = Object.values(totals || {});
    const isDark = document.documentElement.classList.contains('dark');
    const options = {
      chart: { type: 'bar', height: 290, toolbar: { show: false }, background: 'transparent' },
      theme: { mode: isDark ? 'dark' : 'light' },
      colors: ['#0B457F'],
      plotOptions: { bar: { borderRadius: 4, horizontal: true } },
      series: [{ name: 'Total Deteksi', data: values }],
      xaxis: { categories: labels },
      noData: { text: 'Belum ada objek terdeteksi' },
    };
    if (classChart) classChart.updateOptions(options);
    else {
      classChart = new ApexCharts(el, options);
      classChart.render();
    }
  }

  async function loadCameras() {
    const data = await VisionApi.get('/cameras');
    const sel = document.getElementById('filter-camera');
    (data.cameras || []).forEach(c => {
      const opt = document.createElement('option');
      opt.value = c.camera_id;
      opt.textContent = `${c.name} (${c.camera_id})`;
      sel.appendChild(opt);
    });
  }

  async function refresh() {
    const errBox = document.getElementById('analytics-error');
    const errText = document.getElementById('analytics-error-text');
    try {
      if (errBox) {
        errBox.classList.add('hidden');
        errBox.classList.remove('flex');
      }
      const camId = document.getElementById('filter-camera').value;
      const hours = document.getElementById('filter-hours').value;
      const qs = new URLSearchParams({ hours, limit: '100' });
      if (camId) qs.set('camera_id', camId);

      const data = await VisionApi.get(`/analytics?${qs.toString()}`);
      const summary = data.summary || {};
      lastEvents = data.events || [];

      renderTrend(summary.hourly_series || []);
      renderClasses(summary.object_class_totals || {});

      const sumBody = document.getElementById('summary-table-body');
      sumBody.innerHTML = (summary.per_camera || []).map(r => `
        <tr>
          <td class="py-2 pr-3 font-semibold text-slate-900 dark:text-white">${r.camera_id}</td>
          <td class="py-2 px-3">${r.samples}</td>
          <td class="py-2 px-3 font-bold">${r.avg_person}</td>
          <td class="py-2 px-3">${r.max_person}</td>
          <td class="py-2 px-3">${r.avg_objects}</td>
          <td class="py-2 px-3">${r.max_in ?? 0} / ${r.max_out ?? 0}</td>
          <td class="py-2 pl-3">${r.avg_inference_ms} ms</td>
        </tr>
      `).join('') || '<tr><td colspan="7" class="py-4 text-center text-body">Belum ada data pada rentang waktu ini</td></tr>';

      const evBody = document.getElementById('events-table-body');
      evBody.innerHTML = lastEvents.map(ev => {
        const clsStr = Object.entries(ev.object_counts || {}).map(([k, v]) => `${k}:${v}`).join(', ') || '-';
        return `
          <tr>
            <td class="py-2 pr-3">${new Date(ev.observed_at).toLocaleString('id-ID')}</td>
            <td class="py-2 px-3 font-semibold text-slate-900 dark:text-white">${ev.camera_id}</td>
            <td class="py-2 px-3">${ev.detection_mode}</td>
            <td class="py-2 px-3 font-bold">${ev.person_count}</td>
            <td class="py-2 px-3">${ev.total_objects}</td>
            <td class="py-2 px-3">${clsStr}</td>
            <td class="py-2 pl-3">${ev.model_name || '-'}</td>
          </tr>
        `;
      }).join('') || '<tr><td colspan="7" class="py-4 text-center text-body">Belum ada event</td></tr>';
    } catch (err) {
      if (errBox) {
        if (errText) errText.textContent = `Gagal memuat data analitik: ${err?.message || 'kesalahan jaringan'}`;
        errBox.classList.remove('hidden');
        errBox.classList.add('flex');
      }
    }
  }

  function exportCsv() {
    if (!lastEvents.length) return;
    const headers = ['observed_at', 'camera_id', 'detection_mode', 'person_count', 'total_objects', 'count_in', 'count_out', 'fps', 'inference_ms', 'model_name'];
    const rows = lastEvents.map(ev => headers.map(h => JSON.stringify(ev[h] ?? '')).join(','));
    const csv = [headers.join(','), ...rows].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `cctv-analytics-${Date.now()}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  document.addEventListener('DOMContentLoaded', async () => {
    await loadCameras();
    document.getElementById('filter-camera').addEventListener('change', refresh);
    document.getElementById('filter-hours').addEventListener('change', refresh);
    document.getElementById('btn-export-csv').addEventListener('click', exportCsv);
    document.getElementById('btn-analytics-retry')?.addEventListener('click', refresh);
    window.addEventListener('vision-theme-change', refresh);
    refresh();
  });
})();
