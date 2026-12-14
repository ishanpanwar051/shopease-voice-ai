const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

function getCsrfToken() {
  const match = document.cookie.match(/(?:^|;\s*)shopease_csrf=([^;]+)/);
  return match ? decodeURIComponent(match[1]) : '';
}

export async function apiRequest(path, options = {}, _retried = false) {
  const method = (options.method || 'GET').toUpperCase();
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };
  if (['POST', 'PUT', 'PATCH', 'DELETE'].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers['X-CSRF-Token'] = csrf;
    }
  }

  const res = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: 'include',
    headers,
  });

  if (res.status === 401 && !_retried && !path.startsWith('/auth/')) {
    const refreshRes = await fetch(`${API_BASE}/auth/refresh`, {
      method: 'POST',
      credentials: 'include',
      headers: getCsrfToken() ? { 'X-CSRF-Token': getCsrfToken() } : {},
    });
    if (refreshRes.ok) {
      return apiRequest(path, options, true);
    }
    throw new Error('Unauthorized — please sign in again.');
  }
  if (res.status === 401) {
    throw new Error('Unauthorized — please sign in again.');
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = Array.isArray(data.detail)
      ? data.detail.map((d) => d.msg || JSON.stringify(d)).join(', ')
      : data.detail;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return data;
}

export async function loginAdmin(username, password) {
  return apiRequest('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  });
}

export async function logoutAdmin() {
  return apiRequest('/auth/logout', { method: 'POST' }).catch(() => {});
}
