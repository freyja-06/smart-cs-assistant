import { QueryClient } from '@tanstack/react-query';
import { useAuthStore } from '../store/authStore';
export const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, staleTime: 30_000 } },
});
useAuthStore.subscribe((state, previous) => {
  if (state.token !== previous.token) queryClient.clear();
});
