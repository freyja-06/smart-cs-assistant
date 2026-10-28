import axios from 'axios';
import { useAuthStore } from '../store/authStore';
import { MOCK_AUTH_ENABLED } from './authMode';

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_URL || 'http://localhost:3000/api/v1',
  timeout: 15_000,
});
api.interceptors.request.use((config) => {
  const token = useAuthStore.getState().token;
  // Mock sessions never leave the browser.
  if (token && !MOCK_AUTH_ENABLED) config.headers.set('Authorization', `Bearer ${token}`);
  return config;
});
api.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (axios.isAxiosError(error) && error.response?.status === 401) {
      const current = useAuthStore.getState();
      const sent = error.config?.headers.get('Authorization');
      // An old request must not log out a newly signed-in session.
      if (current.token && sent === `Bearer ${current.token}`) current.logout();
    }
    return Promise.reject(error);
  },
);
export default api;
