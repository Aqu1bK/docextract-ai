// docextract-ai/apps/web/components/layout/nav-items.ts

import {
  ClipboardCheck,
  Download,
  FileText,
  LayoutDashboard,
  ScrollText,
  Upload,
  type LucideIcon,
} from 'lucide-react';

/**
 * The application-wide nav definition.
 *
 * One entry per top-level product area, and — since 9D — every href
 * maps 1:1 to a real route: the sidebar is a contract with the user
 * ("clicking this goes there"), so an item without a route (the old
 * /exports and /audit links) or two items sharing a route (the old
 * Review → /documents alias) is a broken promise, not a shortcut.
 * "Review" now opens the review queue at /review; "current" is
 * computed by the sidebar from the active pathname (9B).
 */
export interface NavItem {
  /** Route the item points at. */
  href: string;
  /** Sidebar label (hidden at the 64px collapsed width). */
  label: string;
  /** lucide-react icon shown in both expanded and collapsed states. */
  icon: LucideIcon;
  /** Whether this item is the active route. */
  current: boolean;
}

export const navItems: NavItem[] = [
  { href: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, current: true },
  { href: '/documents', label: 'Documents', icon: FileText, current: false },
  { href: '/upload', label: 'Upload', icon: Upload, current: false },
  { href: '/review', label: 'Review', icon: ClipboardCheck, current: false },
  { href: '/exports', label: 'Exports', icon: Download, current: false },
  { href: '/audit', label: 'Audit', icon: ScrollText, current: false },
];