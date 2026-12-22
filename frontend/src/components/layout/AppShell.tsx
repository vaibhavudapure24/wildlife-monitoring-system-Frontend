import { ReactNode, useState } from 'react';
import { NavLink, useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { motion } from 'framer-motion';
import {
  Bell,
  ChevronLeft,
  ChevronRight,
  KeyRound,
  Menu,
  Moon,
  Search,
  Sun,
  User,
  WifiOff,
  X,
} from 'lucide-react';
import { NAV_ITEMS } from '@/lib/navigation';
import { useAppStore } from '@/store/useAppStore';
import { apiFetch } from '@/lib/api';
import { AlertRecord } from '@/types/api';
import { cn, formatTimeAgo } from '@/lib/utils';
import { CommandPalette } from '@/components/layout/CommandPalette';
import { Toaster } from '@/components/ui/toaster';
import { ChatbotWidget } from '@/modules/Chatbot/ChatbotWidget';

export function AppShell({ children }: { children: ReactNode }) {
  const {
    theme,
    toggleTheme,
    sidebarCollapsed,
    toggleSidebar,
    mobileMenuOpen,
    setMobileMenuOpen,
    setCommandOpen,
    backendOnline,
    authError,
    apiUrl,
  } = useAppStore();
  const [bellOpen, setBellOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const navigate = useNavigate();

  const { data: alertsData } = useQuery<{ count: number; alerts: AlertRecord[] }>({
    queryKey: ['topbar-alerts', apiUrl],
    queryFn: () => apiFetch<{ count: number; alerts: AlertRecord[] }>('/alerts?unacknowledged_only=true&limit=6'),
    refetchInterval: 8000,
    retry: 1,
  });

  const unreadCount = alertsData?.alerts?.length ?? 0;

  return (
    <div className="min-h-screen flex bg-background text-foreground">
      {/* Desktop Collapsible Sidebar */}
      <aside
        className={cn(
          'hidden md:flex flex-col border-r border-border/70 bg-card/60 backdrop-blur-md transition-all duration-200 shrink-0',
          sidebarCollapsed ? 'w-[72px]' : 'w-64'
        )}
      >
        <div className="h-16 flex items-center justify-between px-4 border-b border-border/70">
          {!sidebarCollapsed && (
            <div className="flex items-center gap-2.5 overflow-hidden">
              <div className="h-8 w-8 rounded-lg bg-emerald-500/20 border border-emerald-500/40 flex items-center justify-center text-emerald-400 font-bold">
                W
              </div>
              <div className="truncate">
                <div className="font-display text-sm font-bold tracking-tight">Wildlife AI</div>
                <div className="text-[10px] font-mono-tech text-emerald-400 truncate">DRONE + 4S2P BMS</div>
              </div>
            </div>
          )}
          <button
            onClick={toggleSidebar}
            className="p-1.5 rounded-lg hover:bg-secondary text-muted-foreground hover:text-foreground"
            aria-label="Toggle sidebar"
          >
            {sidebarCollapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto p-2.5 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.path}
                to={item.path}
                end={item.path === '/'}
                title={sidebarCollapsed ? item.label : undefined}
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors',
                    isActive
                      ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/30'
                      : 'text-muted-foreground hover:text-foreground hover:bg-secondary/70',
                    sidebarCollapsed && 'justify-center px-2'
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                {!sidebarCollapsed && <span className="truncate">{item.label}</span>}
              </NavLink>
            );
          })}
        </nav>
      </aside>

      {/* Mobile Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div className="fixed inset-0 bg-black/60" onClick={() => setMobileMenuOpen(false)} />
          <aside className="relative z-10 w-64 bg-card border-r border-border flex flex-col h-full p-3">
            <div className="flex items-center justify-between pb-3 mb-2 border-b border-border">
              <span className="font-display font-bold text-sm">Wildlife AI</span>
              <button onClick={() => setMobileMenuOpen(false)} aria-label="Close navigation">
                <X className="h-5 w-5" />
              </button>
            </div>
            <nav className="flex-1 overflow-y-auto space-y-1">
              {NAV_ITEMS.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.path}
                    to={item.path}
                    end={item.path === '/'}
                    onClick={() => setMobileMenuOpen(false)}
                    className={({ isActive }) =>
                      cn(
                        'flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium',
                        isActive ? 'bg-emerald-500/15 text-emerald-400' : 'text-muted-foreground hover:bg-secondary'
                      )
                    }
                  >
                    <Icon className="h-4 w-4" />
                    <span>{item.label}</span>
                  </NavLink>
                );
              })}
            </nav>
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Bar */}
        <header className="h-16 sticky top-0 z-30 border-b border-border/70 bg-card/75 backdrop-blur-md px-4 lg:px-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 flex-1 min-w-0">
            <button
              onClick={() => setMobileMenuOpen(true)}
              className="md:hidden p-2 rounded-lg hover:bg-secondary"
              aria-label="Open menu"
            >
              <Menu className="h-5 w-5" />
            </button>

            <button
              onClick={() => setCommandOpen(true)}
              className="flex items-center gap-2 w-full max-w-sm rounded-lg border border-border bg-background/60 px-3 py-1.5 text-xs text-muted-foreground hover:border-emerald-500/50 transition"
            >
              <Search className="h-3.5 w-3.5 shrink-0" />
              <span className="truncate flex-1 text-left">Search pages, animals, BMS...</span>
              <kbd className="hidden sm:inline-block rounded bg-secondary px-1.5 py-0.5 text-[10px] font-mono-tech">
                Ctrl+K
              </kbd>
            </button>
          </div>

          <div className="flex items-center gap-2">
            {/* Theme Toggle */}
            <button
              onClick={toggleTheme}
              className="p-2 rounded-lg border border-border/70 hover:bg-secondary transition"
              aria-label="Toggle dark or light theme"
              title="Toggle theme"
            >
              {theme === 'dark' ? <Sun className="h-4 w-4 text-amber-400" /> : <Moon className="h-4 w-4 text-slate-700" />}
            </button>

            {/* Notification Bell */}
            <div className="relative">
              <button
                onClick={() => {
                  setBellOpen((o) => !o);
                  setUserMenuOpen(false);
                }}
                className="relative p-2 rounded-lg border border-border/70 hover:bg-secondary transition"
                aria-label="Notifications"
              >
                <Bell className="h-4 w-4" />
                {unreadCount > 0 && (
                  <span className="absolute -top-1 -right-1 h-4 min-w-[16px] px-1 rounded-full bg-red-500 text-[10px] font-bold text-white flex items-center justify-center">
                    {unreadCount}
                  </span>
                )}
              </button>
              {bellOpen && (
                <div className="absolute right-0 mt-2 w-80 rounded-xl border border-border bg-card shadow-2xl p-3 z-40">
                  <div className="flex items-center justify-between pb-2 mb-2 border-b border-border">
                    <span className="text-xs font-semibold">Unacknowledged Alerts</span>
                    <button
                      onClick={() => {
                        setBellOpen(false);
                        navigate('/alerts');
                      }}
                      className="text-[11px] text-emerald-400 hover:underline"
                    >
                      View all
                    </button>
                  </div>
                  <div className="space-y-2 max-h-60 overflow-y-auto">
                    {unreadCount === 0 ? (
                      <div className="text-xs text-muted-foreground py-4 text-center">No active alerts</div>
                    ) : (
                      alertsData?.alerts.map((a) => (
                        <div key={a.id} className="rounded-lg border border-border/70 p-2 text-xs">
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-amber-400 uppercase">{a.severity}</span>
                            <span className="text-[10px] text-muted-foreground">{formatTimeAgo(a.timestamp)}</span>
                          </div>
                          <div className="text-foreground mt-0.5">{a.message}</div>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* User Menu */}
            <div className="relative">
              <button
                onClick={() => {
                  setUserMenuOpen((o) => !o);
                  setBellOpen(false);
                }}
                className="flex items-center gap-2 rounded-lg border border-border/70 px-2.5 py-1.5 text-xs hover:bg-secondary transition"
              >
                <User className="h-4 w-4 text-emerald-400" />
                <span className="hidden sm:inline font-medium">Ranger Ops</span>
              </button>
              {userMenuOpen && (
                <div className="absolute right-0 mt-2 w-52 rounded-xl border border-border bg-card shadow-2xl p-2 z-40 text-xs">
                  <div className="px-2 py-1.5 border-b border-border mb-1">
                    <div className="font-semibold">Sanctuary Operator</div>
                    <div className="text-[10px] font-mono-tech text-muted-foreground truncate">{apiUrl}</div>
                  </div>
                  <button
                    onClick={() => {
                      setUserMenuOpen(false);
                      navigate('/settings');
                    }}
                    className="w-full text-left px-2 py-1.5 rounded hover:bg-secondary"
                  >
                    Settings &amp; API URL
                  </button>
                  <button
                    onClick={() => {
                      setUserMenuOpen(false);
                      navigate('/status');
                    }}
                    className="w-full text-left px-2 py-1.5 rounded hover:bg-secondary"
                  >
                    System Status
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Backend Offline / Auth Error Banners */}
        {!backendOnline && (
          <div className="bg-red-500/15 border-b border-red-500/40 px-4 py-2 text-xs flex items-center justify-between gap-2 text-red-300">
            <div className="flex items-center gap-2">
              <WifiOff className="h-4 w-4 shrink-0 text-red-400" />
              <span>
                <strong>Backend Offline:</strong> Unable to reach <code className="font-mono-tech">{apiUrl}</code>. Start the FastAPI server or update API URL in Settings.
              </span>
            </div>
            <button
              onClick={() => navigate('/settings')}
              className="px-2.5 py-1 rounded border border-red-400/40 hover:bg-red-500/20 font-medium shrink-0"
            >
              Configure
            </button>
          </div>
        )}
        {backendOnline && authError && (
          <div className="bg-amber-500/15 border-b border-amber-500/40 px-4 py-2 text-xs flex items-center justify-between gap-2 text-amber-300">
            <div className="flex items-center gap-2">
              <KeyRound className="h-4 w-4 shrink-0 text-amber-400" />
              <span>
                <strong>API Key Rejected (403):</strong> Your <code className="font-mono-tech">X-API-Key</code> does not match the backend. Update it in Settings.
              </span>
            </div>
            <button
              onClick={() => navigate('/settings')}
              className="px-2.5 py-1 rounded border border-amber-400/40 hover:bg-amber-500/20 font-medium shrink-0"
            >
              Fix API Key
            </button>
          </div>
        )}

        {/* Route Content */}
        <main className="flex-1 p-4 lg:p-6 overflow-x-hidden">
          <motion.div
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.18 }}
          >
            {children}
          </motion.div>
        </main>
      </div>

      <CommandPalette />
      <Toaster />
      <ChatbotWidget />
    </div>
  );
}
