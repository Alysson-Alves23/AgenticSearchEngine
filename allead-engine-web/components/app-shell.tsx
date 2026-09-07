"use client";

import clsx from "clsx";
import {
  BarChart3,
  Bell,
  BookOpenText,
  Building2,
  ChevronDown,
  CircleHelp,
  GitCompareArrows,
  Menu,
  MessageSquareText,
  Radar,
  Search,
  Settings,
  X,
} from "lucide-react";
import Image from "next/image";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState } from "react";

const navigation = [
  { href: "/", label: "Overview", icon: BarChart3 },
  { href: "/runs", label: "Probe Runs", icon: Radar },
  { href: "/brands", label: "Brands", icon: Building2 },
  { href: "/queries", label: "Queries", icon: MessageSquareText },
  { href: "/evidence", label: "Evidence", icon: BookOpenText },
  { href: "/comparisons", label: "Comparisons", icon: GitCompareArrows },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);

  const active = (href: string) =>
    href === "/" ? pathname === "/" : pathname.startsWith(href);

  return (
    <div className="app-shell">
      <button
        aria-label="Close navigation"
        className={clsx("nav-scrim", menuOpen && "is-open")}
        onClick={() => setMenuOpen(false)}
      />
      <aside className={clsx("sidebar", menuOpen && "is-open")}>
        <div className="brand-lockup">
          <Image src="/allead-mark.svg" width={40} height={40} alt="Allead" priority />
          <div>
            <strong>ALLEAD</strong>
            <span>ENGINE</span>
          </div>
        </div>

        <div className="workspace-switcher">
          <span className="workspace-avatar">NW</span>
          <div>
            <small>WORKSPACE</small>
            <strong>Northwind Global</strong>
          </div>
          <ChevronDown size={15} />
        </div>

        <nav className="primary-nav" aria-label="Main navigation">
          <span className="nav-label">MONITOR</span>
          {navigation.map((item) => (
            <Link key={item.href} href={item.href} onClick={() => setMenuOpen(false)} className={clsx(active(item.href) && "active")}>
              <item.icon size={18} strokeWidth={1.8} />
              <span>{item.label}</span>
              {item.label === "Probe Runs" && <em>248</em>}
            </Link>
          ))}
        </nav>

        <div className="sidebar-bottom">
          <Link href="/settings" onClick={() => setMenuOpen(false)} className={clsx(active("/settings") && "active")}>
            <Settings size={18} strokeWidth={1.8} />
            <span>Settings</span>
          </Link>
          <button type="button">
            <CircleHelp size={18} strokeWidth={1.8} />
            <span>Help & documentation</span>
          </button>
          <div className="profile-row">
            <span className="profile-avatar">MS</span>
            <div>
              <strong>Maya Santos</strong>
              <small>maya@northwind.io</small>
            </div>
            <ChevronDown size={15} />
          </div>
        </div>
      </aside>

      <div className="main-shell">
        <header className="topbar">
          <button className="mobile-menu" aria-label="Open navigation" onClick={() => setMenuOpen(true)}>
            {menuOpen ? <X size={20} /> : <Menu size={20} />}
          </button>
          <div className="global-search">
            <Search size={17} />
            <input aria-label="Search runs, brands, or evidence" placeholder="Search runs, brands, or evidence…" />
            <kbd>⌘ K</kbd>
          </div>
          <div className="topbar-actions">
            <span className="live-indicator"><i /> Systems operational</span>
            <button className="icon-button" aria-label="Notifications"><Bell size={18} /></button>
          </div>
        </header>
        <main>{children}</main>
      </div>
    </div>
  );
}
