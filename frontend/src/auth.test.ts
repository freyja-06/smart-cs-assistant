// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AxiosError, AxiosHeaders } from 'axios';

beforeEach(() => { localStorage.clear(); vi.resetModules(); vi.stubEnv('VITE_MOCK_AUTH', 'false'); });
const session = {
  access_token: 'jwt-test', token_type: 'bearer' as const,
  user: { id: '1', email: 'demo@example.com', full_name: 'Demo', role: 'user' as const },
};
describe('authentication infrastructure', () => {
  it('persists and restores session; logout clears persisted credentials', async () => {
    const { useAuthStore } = await import('./store/authStore');
    useAuthStore.getState().setSession(session);
    expect(JSON.parse(localStorage.getItem('smart-cs-auth')!).state.token).toBe('jwt-test');
    await useAuthStore.persist.rehydrate();
    expect(useAuthStore.getState().user).toEqual(session.user);
    useAuthStore.getState().logout();
    expect(JSON.parse(localStorage.getItem('smart-cs-auth')!).state.token).toBeNull();
  });
  it('rejects malformed persisted users and synchronizes logout from storage', async () => {
    const { useAuthStore } = await import('./store/authStore');
    useAuthStore.getState().setSession(session);
    localStorage.setItem('smart-cs-auth', JSON.stringify({ state: { token: 'bad', user: { id: 1 } }, version: 0 }));
    await useAuthStore.persist.rehydrate();
    expect(useAuthStore.getState().token).toBeNull();
    useAuthStore.getState().setSession(session);
    localStorage.setItem('smart-cs-auth', JSON.stringify({ state: { token: null, user: null }, version: 0 }));
    window.dispatchEvent(new StorageEvent('storage', { key: 'smart-cs-auth', newValue: localStorage.getItem('smart-cs-auth') }));
    expect(useAuthStore.getState().token).toBeNull();
  });
  it('attaches the latest bearer token; 401 clears the session and query cache', async () => {
    const { useAuthStore } = await import('./store/authStore');
    const { queryClient } = await import('./lib/queryClient');
    const { api } = await import('./lib/api');
    useAuthStore.getState().setSession(session);
    queryClient.setQueryData(['private'], 'secret');
    await expect(api.get('/private', { adapter: async config => {
      expect(config.headers.get('Authorization')).toBe('Bearer jwt-test');
      throw new AxiosError('Unauthorized', 'ERR_BAD_REQUEST', config, undefined,
        { status: 401, statusText: 'Unauthorized', headers: new AxiosHeaders(), config, data: {} });
    } })).rejects.toThrow('Unauthorized');
    expect(useAuthStore.getState().token).toBeNull();
    expect(queryClient.getQueryData(['private'])).toBeUndefined();
  });
  it('ignores 403 and does not clear a new session for an old request 401', async () => {
    const { useAuthStore } = await import('./store/authStore');
    const { api } = await import('./lib/api');
    useAuthStore.getState().setSession(session);
    for (const status of [403, 401]) {
      await expect(api.get('/private', { adapter: async config => {
        if (status === 401) useAuthStore.getState().setSession({ ...session, access_token: 'new-token' });
        throw new AxiosError('Rejected', 'ERR_BAD_REQUEST', config, undefined,
          { status, statusText: 'Rejected', headers: new AxiosHeaders(), config, data: {} });
      } })).rejects.toThrow();
      expect(useAuthStore.getState().token).toBe(status === 401 ? 'new-token' : 'jwt-test');
    }
  });
  it('mock login rejects wrong credentials, accepts demo and sends no mock bearer', async () => {
    vi.stubEnv('VITE_MOCK_AUTH', 'true');
    const { login, MOCK_CREDENTIALS } = await import('./services/auth');
    await expect(login({ email: 'bad@example.com', password: 'bad' })).rejects.toThrow();
    const result = await login(MOCK_CREDENTIALS);
    expect(result.user.email).toBe(MOCK_CREDENTIALS.email);
    const { useAuthStore } = await import('./store/authStore');
    useAuthStore.getState().setSession(result);
    const { api } = await import('./lib/api');
    await api.get('/test', { adapter: async config => {
      expect(config.headers.has('Authorization')).toBe(false);
      return { status: 200, statusText: 'OK', headers: {}, config, data: {} };
    } });
    expect(localStorage.getItem('smart-cs-auth')).toBeNull();
    expect(localStorage.getItem('smart-cs-auth-mock')).not.toBeNull();
  });
});
