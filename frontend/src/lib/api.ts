import { useAppStore } from '@/store/useAppStore';

export function getApiBaseUrl(): string {
  return useAppStore.getState().apiUrl.replace(/\/+$/, '');
}

export function getWsUrl(path: string): string {
  const { apiUrl, apiKey } = useAppStore.getState();
  const base = apiUrl.replace(/\/+$/, '');
  if (!base) return '';
  const wsBase = base.replace(/^https:/, 'wss:').replace(/^http:/, 'ws:');
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  const sep = cleanPath.includes('?') ? '&' : '?';
  return apiKey ? `${wsBase}${cleanPath}${sep}api_key=${encodeURIComponent(apiKey)}` : `${wsBase}${cleanPath}`;
}

export function resolveAssetUrl(path: string | null | undefined): string {
  if (!path) return '';
  if (path.startsWith('http://') || path.startsWith('https://') || path.startsWith('data:')) {
    return path;
  }
  const clean = path.startsWith('/') ? path : `/${path}`;
  return `${getApiBaseUrl()}${clean}`;
}

export function resolveAuthorizedUrl(path: string): string {
  const base = resolveAssetUrl(path);
  const { apiKey } = useAppStore.getState();
  if (!apiKey || !base) return base;
  const sep = base.includes('?') ? '&' : '?';
  return `${base}${sep}api_key=${encodeURIComponent(apiKey)}`;
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const { apiUrl, apiKey, setBackendOnline, setAuthError } = useAppStore.getState();
  const baseUrl = apiUrl.replace(/\/+$/, '');
  if (!baseUrl) {
    setBackendOnline(false);
    throw new Error('Backend API URL is not configured. Set VITE_API_URL in Vercel or configure it in Settings.');
  }
  const url = `${baseUrl}${path.startsWith('/') ? path : `/${path}`}`;

  const headers = new Headers(init.headers || {});
  if (apiKey) {
    headers.set('X-API-Key', apiKey);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  try {
    const res = await fetch(url, { ...init, headers });
    setBackendOnline(true);
    if (res.status === 401 || res.status === 403) {
      setAuthError(true);
    } else {
      setAuthError(false);
    }
    if (!res.ok) {
      let msg = `HTTP ${res.status}`;
      try {
        const errJson = await res.json();
        msg = errJson.detail || errJson.error || msg;
      } catch {
        // ignore non-json error body
      }
      throw new Error(msg);
    }
    return (await res.json()) as T;
  } catch (err) {
    if (err instanceof TypeError) {
      setBackendOnline(false);
    }
    throw err;
  }
}
