import { MOCK_AUTH_ENABLED } from './authMode';
// Real authentication and development chat fixtures are independent.
export const MOCK_CHAT_ENABLED = import.meta.env.DEV &&
  (import.meta.env.VITE_MOCK_CHAT === 'true' || MOCK_AUTH_ENABLED);
