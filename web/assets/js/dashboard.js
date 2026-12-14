/* Dashboard ringkasan: KPI, grafik tren 24 jam, status kamera, dan log event terbaru. */
'use strict';

(() => {
  let overviewChart = null;

  function renderChart(series) {
    const el = document.getElementById('chart-overview');
    if (!el || typeof ApexCharts === 'undefined') return;
    const categories = series.map(s => (s.bucket || '').slice(11, 16) || s.bucket);
    const avgData = series.map(s => s.avg_person ?? 0);
    const maxData = series.map(s => s.max_person ?? 0);
    const isDark = document.documentElement.classList.contains('dark');

    const options = {
      chart: { type: 'area', height: 280, toolbar: { show: false }, background: 'transparent' },
      theme: { mode: isDark ? 'dark' : 'light' },
      colors: ['#0B457F', '#FFD42B'],
      stroke: { curve: 'smooth', width: 2 },
      dataLabels: { enabled: false },
      series: [
        { name: 'Rata-rata Orang', data: avgData },
        { name: 'Puncak Orang', data: maxData },
      ],
      xaxis: { categories: categories.length ? categories : ['--'] },
      yaxis: { min: 0, forceNiceScale: true },
      noData: { text: 'Belum ada data deteksi' },
    };

    if (overviewChart) {
      overviewChart.updateOptions(options);
    } else {
      overviewChart = new ApexCharts(el, options);
      overviewChart.render();
    }
  }

  function statusBadge(rt) {
    if (rt?.connected) {
      return '<span class="rounded-sm bg-emerald-100 px-2 py-0.5 text-xs font-semibold text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300">Live</span>';
    }
    if (rt?.running) {
      return '<span class="rounded-sm bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-700 dark:bg-amber-500/20 dark:text-amber-300">Menunggu</span>';
    }
    return '<span class="rounded-sm bg-slate-200 px-2 py-0.5 text-xs font-semibold text-slate-700 dark:bg-slate-600/40 dark:text-bodydark">Berhenti</span>';
  }

  async function refresh() {
    try {
      const data = await VisionApi.get('/overview');
      const kpi = data.kpi || {};
      const settings = data.settings || {};

      document.getElementById('kpi-cameras').textContent = `${kpi.connected_cameras ?? 0} / ${kpi.total_cameras ?? 0}`;
      document.getElementById('kpi-workers').textContent = `Worker berjalan: ${kpi.running_workers ?? 0}`;
      document.getElementById('kpi-people').textContent = kpi.total_people ?? 0;
      document.getElementById('kpi-objects').textContent = kpi.total_objects ?? 0;
      document.getElementById('kpi-model').textContent = settings.model || '--';
      document.getElementById('kpi-mode').textContent = `Mode: ${settings.detection_mode || '--'}`;

      const camBody = document.getElementById('overview-cameras-body');
      camBody.innerHTML = (data.cameras || []).map(cam => {
        const rt = cam.runtime || {};
        const people = rt.connected ? rt.person_count : (cam.latest_event?.person_count ?? '--');
        return `
          <tr class="hover:bg-slate-50 dark:hover:bg-white/5">
            <td class="py-2 pr-2 font-semibold text-slate-900 dark:text-white">
              <a href="live.html?camera=${encodeURIComponent(cam.camera_id)}" class="hover:text-primary hover:underline dark:hover:text-gold">${cam.name}</a>
              <div class="text-xs font-normal text-body dark:text-bodydark">${cam.camera_id}</div>
            </td>
            <td class="py-2 px-2 uppercase">${cam.source_type}</td>
            <td class="py-2 px-2 font-bold">${people}</td>
            <td class="py-2 pl-2">${statusBadge(rt)}</td>
          </tr>
        `;
      }).join('') || '<tr><td colspan="4" class="py-4 text-center text-body">Belum ada kamera terdaftar</td></tr>';

      const evBody = document.getElementById('overview-events-body');
      evBody.innerHTML = (data.recent_events || []).map(ev => {
        const t = ev.observed_at ? new Date(ev.observed_at).toLocaleTimeString('id-ID') : '--';
        return `
          <tr>
            <td class="py-2 pr-3">${t}</td>
            <td class="py-2 px-3 font-semibold text-slate-900 dark:text-white">${ev.camera_id}</td>
            <td class="py-2 px-3">${ev.detection_mode}</td>
            <td class="py-2 px-3 font-bold">${ev.person_count}</td>
            <td class="py-2 px-3">${ev.total_objects}</td>
            <td class="py-2 px-3">${ev.fps}</td>
            <td class="py-2 pl-3">${ev.model_name || '-'}</td>
          </tr>
        `;
      }).join('') || '<tr><td colspan="7" class="py-4 text-center text-body">Belum ada log observasi</td></tr>';

      renderChart(data.analytics_24h?.hourly_series || []);
      const errBox = document.getElementById('overview-error');
      if (errBox) { errBox.classList.add('hidden'); errBox.classList.remove('flex'); }
    } catch (err) {
      const errBox = document.getElementById('overview-error');
      const errText = document.getElementById('overview-error-text');
      if (errBox) {
        if (errText) errText.textContent = `Gagal memuat ringkasan dashboard: ${err?.message || 'kesalahan jaringan'}`;
        errBox.classList.remove('hidden');
        errBox.classList.add('flex');
      }
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('btn-overview-retry')?.addEventListener('click', refresh);
    document.getElementById('btn-start-all')?.addEventListener('click', async () => {
      await VisionApi.post('/runtime/start-all', {});
      refresh();
    });
    document.getElementById('btn-stop-all')?.addEventListener('click', async () => {
      await VisionApi.post('/runtime/stop-all', {});
      refresh();
    });
    window.addEventListener('vision-theme-change', () => refresh());
    refresh();
    setInterval(refresh, 4000);
  });
})();
