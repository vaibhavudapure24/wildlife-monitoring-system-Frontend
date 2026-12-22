import { create } from 'zustand';

export type ThemeMode = 'dark' | 'light';

export interface ToastItem {
  id: string;
  title: string;
  description?: string;
  variant?: 'default' | 'success' | 'warning' | 'destructive';
}

interface AppState {
  theme: ThemeMode;
  sidebarCollapsed: boolean;
  mobileMenuOpen: boolean;
  commandOpen: boolean;
  apiUrl: string;
  apiKey: string;
  backendOnline: boolean;
  authError: boolean;
  toasts: ToastItem[];
  setTheme: (theme: ThemeMode) => void;
  toggleTheme: () => void;
  toggleSidebar: () => void;
  setMobileMenuOpen: (open: boolean) => void;
  setCommandOpen: (open: boolean) => void;
  setApiUrl: (url: string) => void;
  setApiKey: (key: string) => void;
  setBackendOnline: (online: boolean) => void;
  setAuthError: (err: boolean) => void;
  pushToast: (toast: Omit<ToastItem, 'id'>) => void;
  dismissToast: (id: string) => void;
}

const DEFAULT_API_URL = (
  import.meta.env.VITE_API_URL ||
  (!import.meta.env.PROD &&
  typeof window !== 'undefined' &&
  (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')
    ? 'http://localhost:8000'
    : '')
).replace(/\/+$/, '');

function applyThemeClass(theme: ThemeMode) {
  if (typeof document !== 'undefined') {
    document.documentElement.classList.toggle('dark', theme === 'dark');
  }
}

const initialTheme: ThemeMode =
  (typeof window !== 'undefined' && (localStorage.getItem('wildlife_theme') as ThemeMode)) || 'dark';
applyThemeClass(initialTheme);

export const useAppStore = create<AppState>((set) => ({
  theme: initialTheme,
  sidebarCollapsed: false,
  mobileMenuOpen: false,
  commandOpen: false,
  apiUrl:
    (typeof window !== 'undefined' && localStorage.getItem('wildlife_api_url')) ||
    DEFAULT_API_URL,
  apiKey:
    (typeof window !== 'undefined' && localStorage.getItem('wildlife_api_key')) ||
    import.meta.env.VITE_API_KEY ||
    '',
  backendOnline: true,
  authError: false,
  toasts: [],
  setTheme: (theme) => {
    localStorage.setItem('wildlife_theme', theme);
    applyThemeClass(theme);
    set({ theme });
  },
  toggleTheme: () =>
    set((s) => {
      const next: ThemeMode = s.theme === 'dark' ? 'light' : 'dark';
      localStorage.setItem('wildlife_theme', next);
      applyThemeClass(next);
      return { theme: next };
    }),
  toggleSidebar: () => set((s) => ({ sidebarCollapsed: !s.sidebarCollapsed })),
  setMobileMenuOpen: (mobileMenuOpen) => set({ mobileMenuOpen }),
  setCommandOpen: (commandOpen) => set({ commandOpen }),
  setApiUrl: (url) => {
    const cleaned = url.trim().replace(/\/+$/, '');
    localStorage.setItem('wildlife_api_url', cleaned);
    set({ apiUrl: cleaned });
  },
  setApiKey: (apiKey) => {
    localStorage.setItem('wildlife_api_key', apiKey);
    set({ apiKey, authError: false });
  },
  setBackendOnline: (backendOnline) => set({ backendOnline }),
  setAuthError: (authError) => set({ authError }),
  pushToast: (toast) =>
    set((s) => {
      const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
      setTimeout(() => {
        useAppStore.getState().dismissToast(id);
      }, 4500);
      return { toasts: [...s.toasts.slice(-4), { ...toast, id }] };
    }),
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));
