import { QueryClient } from '@tanstack/react-query';
import { useAuthStore } from '../store/authStore';
export const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 30_000 } },
});
useAuthStore.subscribe((state, previous) => {
  if (state.token !== previous.token || state.user?.id !== previous.user?.id || state.user?.role !== previous.user?.role) queryClient.clear();
});
