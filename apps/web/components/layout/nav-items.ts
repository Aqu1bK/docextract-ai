// docextract-ai/apps/web/components/layout/nav-items.ts

import {
  ClipboardCheck,
  Download,
  FileText,
  LayoutDashboard,
  ScrollText,
  Upload,
  Users,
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
 *
 * Since 11.5 the contract is capability-shaped: an item carries the
 * capability its surface requires, and the sidebar renders it only for
 * callers who hold that capability (the hide pattern — a control the
 * user's role can never use is not shown disabled, it is simply not
 * there). The capability strings mirror the backend's gates one-to-one:
 * Upload is documents:upload because /upload is guarded on
 * documents:upload, and so on down the list.
 *
 * Since 12.6 the Administration group holds Users only: the Settings
 * surface was removed (ADR-008) — deploy-varying configuration belongs
 * to the environment layer, not a tenant-scoped page — and the nav
 * never keeps an item whose route no longer exists.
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
  /**
   * Capability the destination requires; undefined = every signed-in
   * user. The sidebar filters on this via can() — never a role check.
   */
  requiredCapability?: string;
  /**
   * 'administration' items render under an "Administration" group
   * heading, visually separating operator surfaces from daily work.
   */
  group?: 'primary' | 'administration';
}

export const navItems: NavItem[] = [
  { href: '/dashboard', label: 'Dashboard', icon: LayoutDashboard, current: true },
  { href: '/documents', label: 'Documents', icon: FileText, current: false },
  {
    href: '/upload',
    label: 'Upload',
    icon: Upload,
    current: false,
    requiredCapability: 'documents:upload',
  },
  {
    href: '/review',
    label: 'Review',
    icon: ClipboardCheck,
    current: false,
    requiredCapability: 'documents:view_queue',
  },
  {
    href: '/exports',
    label: 'Exports',
    icon: Download,
    current: false,
    requiredCapability: 'exports:create',
  },
  {
    href: '/audit',
    label: 'Audit',
    icon: ScrollText,
    current: false,
    requiredCapability: 'audit:read',
  },
  {
    href: '/users',
    label: 'Users',
    icon: Users,
    current: false,
    requiredCapability: 'users:manage',
    group: 'administration',
  },
];