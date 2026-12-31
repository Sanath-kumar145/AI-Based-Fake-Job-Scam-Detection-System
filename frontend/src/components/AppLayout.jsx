import React, { useState } from 'react';
import { Link, NavLink } from 'react-router-dom';
import {
  Bell,
  ChevronLeft,
  ChevronRight,
  Flag,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  ScanSearch,
  Shield,
  User,
  X,
} from 'lucide-react';
import BrandLogo from './BrandLogo';
import { useAuth } from '../context/AuthContext';
import { useData } from '../context/DataContext';

const NAV_ITEMS = [
  { label: 'Dashboard', to: '/dashboard', icon: LayoutDashboard },
  { label: 'Analyze Job', to: '/analyze', icon: ScanSearch },
  { label: 'Scan History', to: '/history', icon: History },
  { label: 'My Reports', to: '/reports', icon: Flag },
  { label: 'Notifications', to: '/notifications', icon: Bell, badgeKey: 'unread' },
  { label: 'Profile', to: '/profile', icon: User },
];

export default function AppLayout({ children }) {
  const { user, isAdmin, logout } = useAuth();
  const { unreadCount } = useData();

  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [isLoggingOut, setIsLoggingOut] = useState(false);

  const handleLogout = async () => {
    if (isLoggingOut) return;
    setIsLoggingOut(true);
    try {
      await logout();
      // Full navigation after logout avoids React Router v7 transition preemption
      // by ProtectedRoute's <Navigate to="/login" /> and clears in-memory state.
      window.location.replace('/');
    } finally {
      setIsLoggingOut(false);
    }
  };

  const displayName = user?.full_name || user?.name || 'User';
  const initials = displayName
    .split(' ')
    .filter(Boolean)
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();

  const SidebarContent = ({ isMobile = false }) => (
    <div className="flex h-full flex-col bg-white border-r border-[#E2E8F0]">
      {/* Brand header */}
      <div
        className={`flex h-16 shrink-0 items-center border-b border-[#E2E8F0] px-4 ${
          collapsed && !isMobile ? 'justify-center' : 'justify-between'
        }`}
      >
        <Link to="/" onClick={() => setMobileOpen(false)}>
          <BrandLogo collapsed={collapsed && !isMobile} />
        </Link>
        {isMobile && (
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            className="rounded-lg p-1.5 text-[#64748B] hover:bg-[#F1F5F9]"
            aria-label="Close navigation menu"
          >
            <X className="h-5 w-5" />
          </button>
        )}
      </div>

      {/* Navigation */}
      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1">
        {!collapsed || isMobile ? (
          <p className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-[#94A3B8]">
            Workspace
          </p>
        ) : null}

        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const badge = item.badgeKey === 'unread' ? unreadCount : 0;
          return (
            <NavLink
              key={item.to}
              to={item.to}
              onClick={() => setMobileOpen(false)}
              title={collapsed && !isMobile ? item.label : undefined}
              className={({ isActive }) =>
                `group flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-all ${
                  isActive
                    ? 'bg-[#EEF2FF] text-[#4F46E5]'
                    : 'text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]'
                } ${collapsed && !isMobile ? 'justify-center' : ''}`
              }
            >
              <div className="relative flex shrink-0 items-center justify-center">
                <Icon className="h-[18px] w-[18px]" />
                {collapsed && !isMobile && badge > 0 && (
                  <span className="absolute -right-1 -top-1 h-2 w-2 rounded-full bg-[#EF4444] ring-2 ring-white" />
                )}
              </div>
              {(!collapsed || isMobile) && (
                <>
                  <span className="flex-1 truncate">{item.label}</span>
                  {badge > 0 && (
                    <span className="rounded-full bg-[#EF4444] px-2 py-0.5 text-[11px] font-bold text-white leading-none">
                      {badge}
                    </span>
                  )}
                </>
              )}
            </NavLink>
          );
        })}

        {/* Admin section */}
        <div className="pt-4 mt-4 border-t border-[#F1F5F9]">
          {(!collapsed || isMobile) && (
            <p className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-[#94A3B8]">
              Administration
            </p>
          )}
          <NavLink
            to="/admin"
            onClick={() => setMobileOpen(false)}
            title={collapsed && !isMobile ? 'Admin Console' : undefined}
            className={({ isActive }) =>
              `group flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition-all ${
                isActive
                  ? 'bg-[#EEF2FF] text-[#4F46E5]'
                  : isAdmin
                  ? 'text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A]'
                  : 'text-[#94A3B8] hover:bg-[#F8FAFC] hover:text-[#475569]'
              } ${collapsed && !isMobile ? 'justify-center' : ''}`
            }
          >
            <Shield className="h-[18px] w-[18px] shrink-0" />
            {(!collapsed || isMobile) && (
              <>
                <span className="flex-1 truncate">Admin Console</span>
                <span
                  className={`text-[10px] font-bold uppercase px-1.5 py-0.5 rounded ${
                    isAdmin
                      ? 'bg-[#EEF2FF] text-[#4F46E5]'
                      : 'bg-[#F1F5F9] text-[#64748B]'
                  }`}
                >
                  {isAdmin ? 'On' : 'Lock'}
                </span>
              </>
            )}
          </NavLink>
        </div>
      </nav>

      {/* Bottom user card & collapse toggle */}
      <div className="border-t border-[#E2E8F0] p-3 space-y-2">
        {(!collapsed || isMobile) && (
          <div className="rounded-xl bg-[#F8FAFC] border border-[#E2E8F0] p-3">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[#4F46E5] text-xs font-bold text-white">
                {initials}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold text-[#0F172A]">
                  {displayName}
                </p>
                <p className="truncate text-xs text-[#64748B] capitalize">
                  {user?.role || 'user'} Account
                </p>
              </div>
            </div>
          </div>
        )}

        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={handleLogout}
            disabled={isLoggingOut}
            title="Sign Out"
            className={`flex flex-1 items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium text-[#475569] hover:bg-[#FEF2F2] hover:text-[#DC2626] transition-colors disabled:opacity-50 ${
              collapsed && !isMobile ? 'justify-center px-2' : ''
            }`}
          >
            <LogOut className="h-4 w-4 shrink-0" />
            {(!collapsed || isMobile) && (
              <span>{isLoggingOut ? 'Signing Out...' : 'Sign Out'}</span>
            )}
          </button>

          {!isMobile && (
            <button
              type="button"
              onClick={() => setCollapsed((c) => !c)}
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-[#E2E8F0] bg-white text-[#64748B] hover:bg-[#F8FAFC] hover:text-[#0F172A] transition-colors"
              aria-label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            >
              {collapsed ? (
                <ChevronRight className="h-4 w-4" />
              ) : (
                <ChevronLeft className="h-4 w-4" />
              )}
            </button>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen flex bg-[#F8FAFC]">
      {/* Desktop / Tablet Collapsible Sidebar */}
      <aside
        className={`hidden md:flex flex-col shrink-0 sticky top-0 h-screen transition-all duration-200 z-30 ${
          collapsed ? 'w-[76px]' : 'w-[252px]'
        }`}
      >
        <SidebarContent />
      </aside>

      {/* Mobile Drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 md:hidden flex">
          <div
            className="fixed inset-0 bg-[#0F172A]/45 backdrop-blur-[2px]"
            onClick={() => setMobileOpen(false)}
          />
          <aside className="relative z-10 w-[268px] max-w-[85vw] h-full shadow-2xl">
            <SidebarContent isMobile />
          </aside>
        </div>
      )}

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Sticky Topbar */}
        <header className="sticky top-0 z-20 h-16 shrink-0 border-b border-[#E2E8F0] bg-white/90 backdrop-blur-md px-4 sm:px-6 lg:px-8 flex items-center justify-between gap-4 no-print">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileOpen(true)}
              className="md:hidden rounded-lg border border-[#E2E8F0] p-2 text-[#475569] hover:bg-[#F8FAFC]"
              aria-label="Open navigation menu"
            >
              <Menu className="h-5 w-5" />
            </button>
            <div className="md:hidden">
              <BrandLogo />
            </div>
            <div className="hidden md:flex items-center gap-2 text-xs text-[#64748B]">
              <span className="inline-flex h-2 w-2 rounded-full bg-[#10B981]" />
              <span>AI Detection Engine</span>
              <span className="font-semibold text-[#0F172A]">v3.4 Active</span>
            </div>
          </div>

          <div className="flex items-center gap-2.5 sm:gap-3">
            <Link
              to="/analyze"
              className="btn-primary !py-2 !px-3.5 text-xs sm:text-sm hidden sm:inline-flex"
            >
              <ScanSearch className="h-4 w-4" />
              <span>New Analysis</span>
            </Link>

            <span
              className="hidden lg:inline-flex items-center gap-1.5 rounded-full border border-[#E2E8F0] bg-[#F8FAFC] px-3 py-1.5 text-xs font-semibold text-[#475569]"
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  isAdmin ? 'bg-[#4F46E5]' : 'bg-[#10B981]'
                }`}
              />
              Role: {isAdmin ? 'Admin' : 'User'}
            </span>

            <Link
              to="/notifications"
              className="relative rounded-lg border border-[#E2E8F0] bg-white p-2 text-[#475569] hover:bg-[#F8FAFC] hover:text-[#0F172A] transition-colors"
              aria-label="Notifications"
            >
              <Bell className="h-4 w-4" />
              {unreadCount > 0 && (
                <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-[#EF4444] px-1 text-[10px] font-bold text-white ring-2 ring-white">
                  {unreadCount}
                </span>
              )}
            </Link>

            <Link
              to="/profile"
              className="flex items-center gap-2 rounded-full border border-[#E2E8F0] bg-white py-1 pl-1 pr-3 hover:bg-[#F8FAFC] transition-colors"
            >
              <div className="flex h-7 w-7 items-center justify-center rounded-full bg-[#4F46E5] text-[11px] font-bold text-white">
                {initials}
              </div>
              <span className="hidden sm:inline text-xs font-semibold text-[#0F172A] max-w-[110px] truncate">
                {displayName.split(' ')[0]}
              </span>
            </Link>
          </div>
        </header>

        {/* Page Container */}
        <main className="flex-1 p-4 sm:p-6 lg:p-8 max-w-[1440px] w-full mx-auto">
          {children}
        </main>
      </div>
    </div>
  );
}
