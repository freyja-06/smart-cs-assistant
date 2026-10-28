import { useState } from 'react';
import type { FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router-dom';
import { ArrowRight, Mail, FlaskConical } from 'lucide-react';
import { login, MOCK_CREDENTIALS } from '../services/auth';
import { useAuthStore } from '../store/authStore';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';
import AuthLayout from '../components/AuthLayout';
import PasswordField from '../components/PasswordField';

export default function Login() {
  const location = useLocation();
  const setSession = useAuthStore(state => state.setSession);
  const [email, setEmail] = useState(typeof location.state?.email === 'string' ? location.state.email : '');
  const [password, setPassword] = useState('');
  const mutation = useMutation({ mutationFn: login, onSuccess: setSession });
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!mutation.isPending) mutation.mutate({ email: email.trim(), password });
  }
  return <AuthLayout kicker="CHÀO MỪNG TRỞ LẠI" title={<>Bắt đầu một ngày<br />làm việc hiệu quả.</>} description="Đăng nhập để tiếp tục vào không gian Smart CS.">
    <form onSubmit={submit} className="login-form" aria-busy={mutation.isPending}>
      <label htmlFor="email">Địa chỉ email</label>
      <div className="input-wrap"><Mail size={18} /><input id="email" name="email" type="email" autoComplete="username" placeholder="ban@congty.com" required value={email} onChange={e => setEmail(e.target.value)} /></div>
      <PasswordField id="password" label="Mật khẩu" value={password} onChange={setPassword} autoComplete="current-password" />
      <Link className="forgot-password-link" to="/forgot-password" state={{ email, from: location.state?.from }}>Quên mật khẩu?</Link>
      {mutation.isError && <p className="form-error" role="alert">{MOCK_AUTH_ENABLED ? mutation.error.message : 'Không thể đăng nhập. Kiểm tra tài khoản hoặc kết nối API.'}</p>}
      <button className="primary-button login-submit" disabled={mutation.isPending}>{mutation.isPending ? 'Đang đăng nhập…' : 'Đăng nhập'}<ArrowRight size={19} /></button>
    </form>
    <p className="auth-switch">Chưa có tài khoản? <Link to="/register" state={{ from: location.state?.from }}>Đăng ký ngay</Link></p>
    {MOCK_AUTH_ENABLED && <aside className="demo-box"><div className="demo-heading"><span><FlaskConical size={16} /> Không gian trải nghiệm</span><span className="subtle-badge">DEMO</span></div><p>Khám phá giao diện bằng tài khoản dùng thử.</p><div className="demo-credentials"><span>{MOCK_CREDENTIALS.email}</span><code>{MOCK_CREDENTIALS.password}</code></div><button type="button" className="text-button" disabled={mutation.isPending} onClick={() => { setEmail(MOCK_CREDENTIALS.email); setPassword(MOCK_CREDENTIALS.password); mutation.reset(); }}>Điền tài khoản demo <ArrowRight size={14} /></button></aside>}
  </AuthLayout>;
}
