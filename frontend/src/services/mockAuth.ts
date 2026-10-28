import type { LoginRequest, LoginResponse, RegisterRequest, User } from '../types/auth';
import { isUser } from '../types/auth';

// Development only: tab-scoped fixtures, never a replacement for server auth.
const STORAGE_KEY = 'smart-cs-demo-accounts';
export const MOCK_CREDENTIALS = { email: 'demo@example.com', password: 'Demo123!' };
interface MockAccount { user: User; salt: string; verifier: string }
function readAccounts(): MockAccount[] {
  const raw: unknown = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || '[]');
  if (!Array.isArray(raw)) return [];
  return raw.filter((entry): entry is MockAccount => !!entry && isUser(entry.user) && typeof entry.salt === 'string' && typeof entry.verifier === 'string');
}
async function deriveVerifier(password: string, salt: string): Promise<string> {
  const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveBits']);
  const bits = await crypto.subtle.deriveBits({ name: 'PBKDF2', salt: new TextEncoder().encode(salt), iterations: 100_000, hash: 'SHA-256' }, key, 256);
  return Array.from(new Uint8Array(bits), byte => byte.toString(16).padStart(2, '0')).join('');
}
function session(user: User): LoginResponse {
  return { access_token: 'mock-session-' + crypto.randomUUID(), token_type: 'bearer', user };
}
export async function mockLogin(credentials: LoginRequest): Promise<LoginResponse> {
  if (credentials.email === MOCK_CREDENTIALS.email && credentials.password === MOCK_CREDENTIALS.password) {
    return session({ id: 'demo-1', email: credentials.email, full_name: 'Người dùng Demo', role: 'agent' });
  }
  const account = readAccounts().find(entry => entry.user.email === credentials.email);
  if (!account || await deriveVerifier(credentials.password, account.salt) !== account.verifier) {
    throw new Error('Email hoặc mật khẩu không đúng.');
  }
  return session(account.user);
}
export async function mockRegister(input: RegisterRequest): Promise<void> {
  const accounts = readAccounts();
  if (input.email === MOCK_CREDENTIALS.email || accounts.some(entry => entry.user.email === input.email)) {
    throw new Error('Email này đã được đăng ký. Hãy đăng nhập hoặc dùng email khác.');
  }
  const salt = crypto.randomUUID();
  const verifier = await deriveVerifier(input.password, salt);
  // Re-read after the async derivation so concurrent submissions cannot overwrite.
  const latest = readAccounts();
  if (latest.some(entry => entry.user.email === input.email)) throw new Error('Email này đã được đăng ký.');
  latest.push({ user: { id: crypto.randomUUID(), email: input.email, full_name: input.full_name, role: 'agent' }, salt, verifier });
  sessionStorage.setItem(STORAGE_KEY, JSON.stringify(latest));
}
