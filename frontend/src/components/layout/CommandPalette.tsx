import { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Search, Moon, Sun, ExternalLink, X } from 'lucide-react';
import { AnimatePresence, motion } from 'framer-motion';
import { NAV_ITEMS } from '@/lib/navigation';
import { useAppStore } from '@/store/useAppStore';

export function CommandPalette() {
  const { commandOpen, setCommandOpen, toggleTheme, theme, apiUrl } = useAppStore();
  const [query, setQuery] = useState('');
  const navigate = useNavigate();

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCommandOpen(!useAppStore.getState().commandOpen);
      } else if (e.key === 'Escape') {
        setCommandOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [setCommandOpen]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return NAV_ITEMS;
    return NAV_ITEMS.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.keywords.some((k) => k.includes(q))
    );
  }, [query]);

  if (!commandOpen) return null;

  return (
    <AnimatePresence>
      <div
        className="fixed inset-0 z-50 flex items-start justify-center bg-black/60 backdrop-blur-sm pt-20 px-4"
        onClick={() => setCommandOpen(false)}
      >
        <motion.div
          initial={{ opacity: 0, scale: 0.96, y: -8 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.96 }}
          className="w-full max-w-lg rounded-2xl border border-border bg-card shadow-2xl overflow-hidden"
          onClick={(e) => e.stopPropagation()}
        >
          <div className="flex items-center gap-3 border-b border-border px-4 py-3">
            <Search className="h-4 w-4 text-muted-foreground" />
            <input
              autoFocus
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Jump to page or action... (Ctrl+K)"
              className="flex-1 bg-transparent text-sm outline-none placeholder:text-muted-foreground"
            />
            <button onClick={() => setCommandOpen(false)} aria-label="Close command palette">
              <X className="h-4 w-4 text-muted-foreground hover:text-foreground" />
            </button>
          </div>

          <div className="max-h-80 overflow-y-auto p-2 space-y-1">
            <div className="px-2 py-1 text-[10px] font-mono-tech uppercase text-muted-foreground">
              Navigation
            </div>
            {filtered.map((item) => {
              const Icon = item.icon;
              return (
                <button
                  key={item.path}
                  onClick={() => {
                    navigate(item.path);
                    setCommandOpen(false);
                    setQuery('');
                  }}
                  className="w-full flex items-center gap-3 rounded-lg px-3 py-2 text-sm hover:bg-secondary/80 text-left transition"
                >
                  <Icon className="h-4 w-4 text-emerald-400" />
                  <span className="flex-1">{item.label}</span>
                  <span className="text-[11px] font-mono-tech text-muted-foreground">{item.path}</span>
                </button>
              );
            })}

            <div className="px-2 pt-2 pb-1 text-[10px] font-mono-tech uppercase text-muted-foreground">
              Quick Actions
            </div>
            <button
              onClick={() => {
                toggleTheme();
                setCommandOpen(false);
              }}
              className="w-full flex items-center gap-3 rounded-lg px-3 py-2 text-sm hover:bg-secondary/80 text-left"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4 text-sky-400" />}
              <span>Switch to {theme === 'dark' ? 'Light' : 'Dark'} Theme</span>
            </button>
            <a
              href={`${apiUrl}/docs`}
              target="_blank"
              rel="noreferrer"
              onClick={() => setCommandOpen(false)}
              className="w-full flex items-center gap-3 rounded-lg px-3 py-2 text-sm hover:bg-secondary/80 text-left"
            >
              <ExternalLink className="h-4 w-4 text-emerald-400" />
              <span>Open FastAPI Swagger Docs (/docs)</span>
            </a>
          </div>
        </motion.div>
      </div>
    </AnimatePresence>
  );
}
