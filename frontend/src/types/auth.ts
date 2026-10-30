export type Role = 'admin' | 'user';
export interface User { id: string; email: string; full_name: string; role: Role }
export interface LoginRequest { email: string; password: string }
export interface LoginResponse { access_token: string; token_type: 'bearer'; user: User }
export interface RegisterRequest { full_name: string; email: string; password: string }
export interface PasswordResetRequest { email: string }
export function isRole(value: unknown): value is Role { return value === 'admin' || value === 'user'; }
export function isUser(value: unknown): value is User {
  if (!value || typeof value !== 'object') return false;
  const user = value as Record<string, unknown>;
  return ['id', 'email', 'full_name'].every(key => typeof user[key] === 'string' && user[key].trim() !== '') && isRole(user.role);
}
// Only old local mock data may migrate from "agent" to the least-privileged role.
export function restoreUser(value: unknown, allowLegacyMock = false): User | null {
  if (isUser(value)) return value;
  if (allowLegacyMock && value && typeof value === 'object' && 'role' in value && value.role === 'agent') {
    const migrated = { ...value, role: 'user' };
    if (isUser(migrated)) return migrated;
  }
  return null;
}
