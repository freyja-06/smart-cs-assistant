import type { Role } from '../types/auth';
export function roleHome(role: Role): string { return role === 'admin' ? '/admin/products' : '/chat'; }
export function canAccessPath(role: Role, pathname: string): boolean {
  if (role === 'admin') return /^\/admin(?:\/|$)/.test(pathname);
  return ['/chat', '/my-tickets', '/products', '/overview'].includes(pathname.replace(/\/$/, '')) || /^\/my-tickets\/[^/]+\/?$/.test(pathname);
}
export function postLoginDestination(role: Role, from: unknown): string {
  if (typeof from !== 'string' || !from.startsWith('/') || from.startsWith('//') || from.includes('\\')) return roleHome(role);
  try {
    const target = new URL(from, 'https://smartcs.local');
    if (target.origin !== 'https://smartcs.local' || !canAccessPath(role, target.pathname)) return roleHome(role);
    return target.pathname + target.search + target.hash;
  } catch { return roleHome(role); }
}
