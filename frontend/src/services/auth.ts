import axios from 'axios';
import { api } from '../lib/api';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';
import type { LoginRequest, LoginResponse, RegisterRequest, PasswordResetRequest } from '../types/auth';
import { isUser } from '../types/auth';
import { mockLogin, mockRegister } from './mockAuth';
export { MOCK_CREDENTIALS, MOCK_ADMIN_CREDENTIALS } from './mockAuth';

const normalizeEmail = (email: string) => email.trim().toLowerCase();
const delay = () => new Promise(resolve => setTimeout(resolve, 350));
function validateEmail(email: string) {
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw new Error('Vui lòng nhập địa chỉ email hợp lệ.');
}
export async function login(credentials: LoginRequest): Promise<LoginResponse> {
  const input = { ...credentials, email: normalizeEmail(credentials.email) };
  if (MOCK_AUTH_ENABLED) { await delay(); return mockLogin(input); }
  const { data } = await api.post<LoginResponse>('/auth/login', input);
  if (!data || typeof data.access_token !== 'string' || !data.access_token || data.token_type !== 'bearer' || !isUser(data.user)) {
    throw new Error('Response đăng nhập không đúng hợp đồng API.');
  }
  return data;
}
export async function register(credentials: RegisterRequest): Promise<void> {
  const input = { full_name: credentials.full_name.trim(), email: normalizeEmail(credentials.email), password: credentials.password };
  validateEmail(input.email);
  if (!input.full_name || input.full_name.length > 100) throw new Error('Họ và tên phải có từ 1 đến 100 ký tự.');
  if (input.password.length < 8) throw new Error('Mật khẩu cần ít nhất 8 ký tự.');
  if (MOCK_AUTH_ENABLED) { await delay(); return mockRegister(input); }
  try {
    await api.post('/auth/register', input);
  } catch (error) {
    if (axios.isAxiosError(error) && error.response?.status === 409) throw new Error('Email này đã được đăng ký. Hãy đăng nhập hoặc dùng email khác.');
    if (axios.isAxiosError(error) && error.response?.status === 429) throw new Error('Bạn đã gửi quá nhiều yêu cầu. Vui lòng thử lại sau.');
    throw new Error('Chưa thể tạo tài khoản. Vui lòng kiểm tra thông tin và thử lại.');
  }
}
export async function requestPasswordReset({ email }: PasswordResetRequest): Promise<void> {
  const input = { email: normalizeEmail(email) };
  validateEmail(input.email);
  if (MOCK_AUTH_ENABLED) { await delay(); return; }
  try {
    await api.post('/auth/forgot-password', input);
  } catch (error) {
    if (axios.isAxiosError(error) && error.response?.status === 429) throw new Error('Bạn đã gửi quá nhiều yêu cầu. Vui lòng thử lại sau.');
    throw new Error('Chưa thể gửi yêu cầu. Vui lòng thử lại sau.');
  }
}
