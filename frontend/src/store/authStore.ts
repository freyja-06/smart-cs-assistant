import { create } from 'zustand';
import { createJSONStorage, persist } from 'zustand/middleware';
import type { LoginResponse, User } from '../types/auth';
import { isUser, restoreUser } from '../types/auth';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';
interface AuthState {
  token: string | null; user: User | null;
  setSession: (session: LoginResponse) => void;
  logout: () => void;
}
export const useAuthStore = create<AuthState>()(persist(
  set => ({
    token: null, user: null,
    setSession: session => {
      if (!session.access_token?.trim() || session.token_type !== 'bearer' || !isUser(session.user))
        throw new Error('Phiên đăng nhập không hợp lệ.');
      set({ token: session.access_token, user: session.user });
    },
    logout: () => set({ token: null, user: null }),
  }),
  {
    name: MOCK_AUTH_ENABLED ? 'smart-cs-auth-mock' : 'smart-cs-auth',
    storage: createJSONStorage(() => localStorage),
    partialize: ({ token, user }) => ({ token, user }),
    merge: (persisted, current) => {
      const saved = persisted as Partial<AuthState> | undefined;
      const user = restoreUser(saved?.user, MOCK_AUTH_ENABLED);
      return saved && typeof saved.token === 'string' && saved.token.trim() && user
        ? { ...current, token: saved.token, user }
        : { ...current, token: null, user: null };
    },
  },
));
window.addEventListener('storage', event => {
  if (event.key === useAuthStore.persist.getOptions().name || event.key === null) {
    if (event.newValue === null) useAuthStore.getState().logout();
    else void useAuthStore.persist.rehydrate();
  }
});
