import type { LoginRequest, RegisterRequest } from '../types/auth';
const emailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
export function validateLogin(input: LoginRequest): { email?: string; password?: string } {
  return {
    ...(!emailPattern.test(input.email.trim()) ? { email: 'Vui lòng nhập địa chỉ email hợp lệ.' } : {}),
    ...(input.password.length > 72 ? { password: 'Mật khẩu không được quá 72 ký tự.' } : {}), ...(!input.password ? { password: 'Vui lòng nhập mật khẩu.' } : {}),
  };
}
export function validateRegistration(input: RegisterRequest, confirmation: string): { full_name?: string; email?: string; password?: string; confirmation?: string } {
  return {
    ...validateLogin(input),
    ...(!input.full_name.trim() || input.full_name.trim().length > 255 ? { full_name: 'Họ và tên phải có từ 1 đến 255 ký tự.' } : {}),
    ...(input.password.length < 8 ? { password: 'Mật khẩu cần ít nhất 8 ký tự.' } : {}),
    ...(input.password !== confirmation || !confirmation ? { confirmation: 'Mật khẩu xác nhận chưa trùng khớp.' } : {}),
  };
}
