import type { User } from '../types/auth';
import { useAuthStore } from '../store/authStore';

export type TicketIdentity = Pick<User, 'id' | 'role'>;

export const ticketKeys = {
  root: (user: TicketIdentity) => ['tickets', user.id, user.role] as const,
  list: (user: TicketIdentity) => [...ticketKeys.root(user), 'list'] as const,
  detail: (user: TicketIdentity, id: string) => [...ticketKeys.root(user), 'detail', id] as const,
  messages: (user: TicketIdentity, id: string) => [...ticketKeys.root(user), 'messages', id] as const,
  confirmation: (user: TicketIdentity, proposalId: string) => [...ticketKeys.root(user), 'confirmation', proposalId] as const,
};

export const ticketPolling = { refetchInterval: 15_000, refetchIntervalInBackground: false, refetchOnWindowFocus: 'always', retry: false } as const;

export const ticketStatusLabels = { open: 'Mới tạo', in_progress: 'Đang xử lý', closed: 'Đã đóng' } as const;

export function isTicketSession(user: TicketIdentity, token: string | null) {
  const session = useAuthStore.getState();
  return !!token && session.token === token && session.user?.id === user.id && session.user.role === user.role;
}

export function ticketListBackLink(base: string, state: unknown) {
  const from = (state as { from?: unknown } | null)?.from;
  return typeof from === 'string' && (from === base || from.startsWith(`${base}?`)) ? from : base;
}
