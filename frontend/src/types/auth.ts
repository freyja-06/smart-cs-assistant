export interface User {
  id: string;
  email: string;
  full_name: string;
  role: string;
}
export interface LoginRequest { email: string; password: string }
export interface LoginResponse {
  access_token: string;
  token_type: 'bearer';
  user: User;
}
export function isUser(value: unknown): value is User {
  if (!value || typeof value !== 'object') return false;
  const user = value as Record<string, unknown>;
  return ['id', 'email', 'full_name', 'role'].every(key => typeof user[key] === 'string' && user[key] !== '');
}

export interface RegisterRequest { full_name: string; email: string; password: string }
export interface PasswordResetRequest { email: string }
