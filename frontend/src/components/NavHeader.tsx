import { useEffect, useState } from 'react';
import type { AuthenticatedUser } from '../types/api';

export type AppView = 'overview' | 'report' | 'matches' | 'pickup' | 'staff';

interface NavHeaderProps {
  user: AuthenticatedUser;
  activeView: AppView;
  progressFraction: number;
  unreadNotifications: number;
  onNavigate: (view: AppView) => void;
  onSignOut: () => void;
}

export function NavHeader({
  user,
  activeView,
  progressFraction,
  unreadNotifications,
  onNavigate,
  onSignOut,
}: NavHeaderProps) {
  const [hiddenOnScroll, setHiddenOnScroll] = useState(false);

  useEffect(() => {
    let lastY = window.scrollY;
    const onScroll = () => {
      const y = window.scrollY;
      setHiddenOnScroll(y > lastY && y > 160);
      lastY = y;
    };
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, []);

  const isStaff = user.role === 'staff' || user.role === 'admin';
  const navItems: Array<{ id: AppView; label: string }> = [
    {
      id: 'overview',
      label: unreadNotifications > 0 ? `Overview (${unreadNotifications})` : 'Overview',
    },
    { id: 'report', label: 'Report' },
    { id: 'matches', label: 'Matches' },
    { id: 'pickup', label: 'Pickup' },
  ];
  if (isStaff) {
    navItems.push({ id: 'staff', label: 'Staff queue' });
  }

  return (
    <header className={hiddenOnScroll ? 'nav hide' : 'nav'}>
      <div className="bar">
        <a
          className="brand"
          href="#main"
          onClick={(e) => {
            e.preventDefault();
            onNavigate('overview');
          }}
        >
          <b>Find</b> <i>It</i> <u>Detective</u>
        </a>

        <nav className="nav-links" aria-label="Primary">
          {navItems.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-current={activeView === item.id ? 'page' : undefined}
              onClick={() => onNavigate(item.id)}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <div className="acts">
          <span className="role-badge" aria-label={`Signed in as ${user.role}`}>
            {user.role}
          </span>
          <button type="button" className="pill ghost sm" onClick={onSignOut}>
            Sign out
          </button>
        </div>
      </div>

      <div
        className="tb"
        aria-hidden="true"
        style={{ '--sp': Math.max(0.08, Math.min(1, progressFraction)) } as React.CSSProperties}
      />
    </header>
  );
}
