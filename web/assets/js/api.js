/* Same-origin REST client for CCTV Vision API. */
'use strict';

window.VisionApi = (() => {
  async function request(method, path, body) {
    const opts = {
      method,
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    };
    if (body !== undefined) {
      opts.headers['Content-Type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    const response = await fetch(`/api/v1${path}`, opts);
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = payload.error || {};
      throw new Error(error.message || `HTTP ${response.status}`);
    }
    return payload;
  }

  return {
    get: path => request('GET', path),
    post: (path, body) => request('POST', path, body),
    put: (path, body) => request('PUT', path, body),
    del: path => request('DELETE', path),
  };
})();
