import axios from 'axios';
import { api } from '../lib/api';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';
import { apiErrorMessage } from '../lib/apiError';
import type { LoginRequest, LoginResponse, RegisterRequest, PasswordResetRequest } from '../types/auth';
import { isUser } from '../types/auth';
import { mockLogin, mockRegister } from './mockAuth';
export { MOCK_CREDENTIALS, MOCK_ADMIN_CREDENTIALS } from './mockAuth';

const normalizeEmail = (email: string) => email.trim().toLowerCase();
const delay = () => new Promise(resolve => setTimeout(resolve, 350));
function validateEmail(email: string) {
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw new Error('Vui lòng nhập địa chỉ email hợp lệ.');
}
// Translate the backend contract at the boundary; keep the existing store/UI shape.
export function normalizeAuthResponse(data: unknown): LoginResponse {
  const response = data as { access_token?: unknown; user?: { id?: unknown; email?: unknown; fullName?: unknown; role?: unknown } } | null;
  const user = response?.user && {
    id: response.user.id, email: response.user.email,
    full_name: response.user.fullName, role: response.user.role,
  };
  if (typeof response?.access_token !== 'string' || !response.access_token.trim() || !isUser(user))
    throw new Error('Response đăng nhập không đúng hợp đồng API.');
  return { access_token: response.access_token, token_type: 'bearer', user };
}
export async function login(credentials: LoginRequest): Promise<LoginResponse> {
  const input = { ...credentials, email: normalizeEmail(credentials.email) };
  if (MOCK_AUTH_ENABLED) { await delay(); return mockLogin(input); }
  try {
    return normalizeAuthResponse((await api.post('/auth/login', input)).data);
  } catch (error) {
    if (axios.isAxiosError(error) && error.response?.status === 401) throw new Error('Email hoặc mật khẩu không đúng.');
    throw new Error(apiErrorMessage(error, 'Không thể đăng nhập. Vui lòng thử lại.'));
  }
}
export async function register(credentials: RegisterRequest): Promise<void> {
  const input = { full_name: credentials.full_name.trim(), email: normalizeEmail(credentials.email), password: credentials.password };
  validateEmail(input.email);
  if (!input.full_name || input.full_name.length > 255) throw new Error('Họ và tên phải có từ 1 đến 255 ký tự.');
  if (input.password.length < 8) throw new Error('Mật khẩu cần ít nhất 8 ký tự.');
  if (input.password.length > 72) throw new Error('Mật khẩu không được quá 72 ký tự.');
  if (MOCK_AUTH_ENABLED) { await delay(); return mockRegister(input); }
  try {
    await api.post('/auth/register', { fullName: input.full_name, email: input.email, password: input.password });
  } catch (error) {
    if (axios.isAxiosError(error) && error.response?.status === 409) throw new Error('Email này đã được đăng ký. Hãy đăng nhập hoặc dùng email khác.');
    throw new Error(apiErrorMessage(error, 'Chưa thể tạo tài khoản. Vui lòng thử lại.'));
  }
}
export async function requestPasswordReset({ email }: PasswordResetRequest): Promise<void> {
  validateEmail(normalizeEmail(email));
  if (MOCK_AUTH_ENABLED) { await delay(); return; }
  throw new Error('Chưa thể gửi yêu cầu: chức năng khôi phục mật khẩu chưa được hỗ trợ.');
}
