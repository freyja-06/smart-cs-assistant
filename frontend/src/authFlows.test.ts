/// <reference types="node" />
// @vitest-environment jsdom
import { webcrypto } from 'node:crypto';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AxiosError, AxiosHeaders } from 'axios';

beforeEach(() => {
  sessionStorage.clear();
  localStorage.clear();
  vi.resetModules();
  vi.stubEnv('VITE_MOCK_AUTH', 'true');
  vi.stubGlobal('crypto', webcrypto);
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

const account = { full_name: '  Test User  ', email: '  NEW@example.com  ', password: 'DemoOnly123!' };
describe('registration and password recovery', () => {
  it('registers a normalized demo account, survives module reload, and verifies passwords without storing plaintext', async () => {
    const { register } = await import('./services/auth');
    await register(account);
    const saved = sessionStorage.getItem('smart-cs-demo-accounts')!;
    expect(saved).not.toContain(account.password);
    expect(saved).toContain('verifier');
    vi.resetModules();
    const { login } = await import('./services/auth');
    const result = await login({ email: ' NEW@example.com ', password: account.password });
    expect(result.user).toMatchObject({ email: 'new@example.com', full_name: 'Test User', role: 'user' as const });
    await expect(login({ email: 'new@example.com', password: 'incorrect' })).rejects.toThrow('Email hoặc mật khẩu');
    expect(localStorage.getItem('smart-cs-auth')).toBeNull();
  });
  it('rejects duplicate and reserved demo emails', async () => {
    const { register, MOCK_CREDENTIALS, MOCK_ADMIN_CREDENTIALS } = await import('./services/auth');
    await register(account);
    await expect(register({ ...account, email: 'new@example.com' })).rejects.toThrow('đã được đăng ký');
    await expect(register({ ...account, email: MOCK_CREDENTIALS.email })).rejects.toThrow('đã được đăng ký');
    await expect(register({ ...account, email: MOCK_ADMIN_CREDENTIALS.email })).rejects.toThrow('đã được đăng ký');
  });
  it('rejects invalid registration fields before storing an account', async () => {
    const { register } = await import('./services/auth');
    await expect(register({ ...account, full_name: '  ' })).rejects.toThrow('Họ và tên');
    await expect(register({ ...account, password: 'short' })).rejects.toThrow('8 ký tự');
    await expect(register({ ...account, email: 'invalid' })).rejects.toThrow('email hợp lệ');
    expect(sessionStorage.getItem('smart-cs-demo-accounts')).toBeNull();
  });
  it('simulates recovery for any valid email without network or password changes', async () => {
    const { register, login, requestPasswordReset } = await import('./services/auth');
    const { api } = await import('./lib/api');
    const post = vi.spyOn(api, 'post');
    await register(account);
    await requestPasswordReset({ email: 'new@example.com' });
    await requestPasswordReset({ email: 'unknown@example.com' });
    expect(post).not.toHaveBeenCalled();
    await expect(login({ email: 'new@example.com', password: account.password })).resolves.toMatchObject({ user: { email: 'new@example.com' } });
    await expect(requestPasswordReset({ email: 'invalid' })).rejects.toThrow('email hợp lệ');
  });
  it('uses proposed backend endpoints with exact request fields when mock is disabled', async () => {
    vi.stubEnv('VITE_MOCK_AUTH', 'false');
    const { api } = await import('./lib/api');
    const calls: Array<{ url?: string; body: unknown }> = [];
    api.defaults.adapter = async config => {
      calls.push({ url: config.url, body: JSON.parse(config.data) });
      return { status: 201, statusText: 'Created', headers: {}, config, data: { message: 'Accepted' } };
    };
    const { register, requestPasswordReset } = await import('./services/auth');
    await register(account);
    await requestPasswordReset({ email: account.email });
    expect(calls).toEqual([
      { url: '/auth/register', body: { full_name: 'Test User', email: 'new@example.com', password: account.password } },
      { url: '/auth/forgot-password', body: { email: 'new@example.com' } },
    ]);
    expect(sessionStorage.getItem('smart-cs-demo-accounts')).toBeNull();
  });
  it('surfaces registration conflicts and recovery failures instead of false success', async () => {
    vi.stubEnv('VITE_MOCK_AUTH', 'false');
    const { api } = await import('./lib/api');
    api.defaults.adapter = async config => {
      const status = config.url === '/auth/register' ? 409 : 503;
      throw new AxiosError('Rejected', 'ERR_BAD_REQUEST', config, undefined,
        { status, statusText: 'Rejected', headers: new AxiosHeaders(), config, data: {} });
    };
    const { register, requestPasswordReset } = await import('./services/auth');
    await expect(register(account)).rejects.toThrow('đã được đăng ký');
    await expect(requestPasswordReset({ email: account.email })).rejects.toThrow('Chưa thể gửi yêu cầu');
  });
});

it('provides separate customer and admin fixtures', async () => {
  const { login, MOCK_CREDENTIALS, MOCK_ADMIN_CREDENTIALS } = await import('./services/auth');
  expect((await login(MOCK_CREDENTIALS)).user.role).toBe('user');
  expect((await login(MOCK_ADMIN_CREDENTIALS)).user.role).toBe('admin');
  await expect(login({ ...MOCK_ADMIN_CREDENTIALS, password: 'wrong' })).rejects.toThrow();
});
it('migrates only old mock persisted sessions to user', async () => {
  const old = { token: 'mock-session-old', user: { id: 'old', email: 'old@example.com', full_name: 'Old', role: 'agent' } };
  localStorage.setItem('smart-cs-auth-mock', JSON.stringify({ state: old, version: 0 }));
  const { useAuthStore } = await import('./store/authStore');
  await useAuthStore.persist.rehydrate();
  expect(useAuthStore.getState().user?.role).toBe('user');
  vi.resetModules(); vi.stubEnv('VITE_MOCK_AUTH', 'false');
  localStorage.setItem('smart-cs-auth', JSON.stringify({ state: old, version: 0 }));
  const real = await import('./store/authStore');
  await real.useAuthStore.persist.rehydrate();
  expect(real.useAuthStore.getState().token).toBeNull();
});