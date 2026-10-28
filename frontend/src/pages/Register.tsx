import { useState } from 'react';
import type { FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Mail, UserRound } from 'lucide-react';
import AuthLayout from '../components/AuthLayout';
import PasswordField from '../components/PasswordField';
import { register } from '../services/auth';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';

export default function Register() {
  const location = useLocation();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [validationError, setValidationError] = useState('');
  const mutation = useMutation({ mutationFn: register, onSuccess: () => { setPassword(''); setConfirmation(''); } });
  function submit(event: FormEvent) {
    event.preventDefault();
    setValidationError('');
    if (mutation.isPending) return;
    if (!name.trim()) return setValidationError('Vui lòng nhập họ và tên.');
    if (password !== confirmation) return setValidationError('Mật khẩu xác nhận chưa trùng khớp.');
    mutation.mutate({ full_name: name.trim(), email: email.trim(), password });
  }
  const loginState = { email: mutation.variables?.email ?? email, from: location.state?.from };
  return <AuthLayout kicker="CÙNG BẮT ĐẦU" title="Tạo tài khoản của bạn." description="Tham gia Smart CS để cùng xây dựng những trải nghiệm tốt hơn.">
    {mutation.isSuccess ? <section className="auth-success" role="status"><span className="success-icon"><CheckCircle2 size={30} /></span><h3>Đăng ký thành công</h3><p>{MOCK_AUTH_ENABLED ? 'Tài khoản demo đã sẵn sàng. Bạn có thể đăng nhập trong tab này.' : 'Tài khoản đã được tạo. Bạn có thể đăng nhập để tiếp tục.'}</p><Link className="primary-button" to="/login" state={loginState}>Đến trang đăng nhập <ArrowRight size={18} /></Link></section> : <>
      <form className="login-form" onSubmit={submit} aria-busy={mutation.isPending}>
        <label htmlFor="full-name">Họ và tên</label>
        <div className="input-wrap"><UserRound size={18} /><input id="full-name" name="full_name" autoComplete="name" placeholder="Nguyễn Văn An" required maxLength={100} value={name} onChange={event => setName(event.target.value)} /></div>
        <label htmlFor="register-email">Địa chỉ email</label>
        <div className="input-wrap"><Mail size={18} /><input id="register-email" name="email" type="email" autoComplete="email" placeholder="ban@congty.com" required value={email} onChange={event => setEmail(event.target.value)} /></div>
        <PasswordField id="new-password" label="Mật khẩu" value={password} onChange={setPassword} minLength={8} describedBy="password-hint" />
        <p className="field-hint" id="password-hint">Sử dụng ít nhất 8 ký tự.</p>
        <PasswordField id="confirm-password" label="Xác nhận mật khẩu" value={confirmation} onChange={setConfirmation} minLength={8} />
        {(validationError || mutation.isError) && <p className="form-error" role="alert">{validationError || mutation.error?.message}</p>}
        <button className="primary-button login-submit" disabled={mutation.isPending}>{mutation.isPending ? 'Đang tạo tài khoản…' : 'Tạo tài khoản'}<ArrowRight size={19} /></button>
      </form>
      <p className="auth-switch">Đã có tài khoản? <Link to="/login" state={loginState}>Đăng nhập</Link></p>
    </>}
    {MOCK_AUTH_ENABLED && <aside className="demo-box"><div className="demo-heading"><strong>Đăng ký dùng thử</strong><span className="subtle-badge">DEMO</span></div><p>Tài khoản thử chỉ tồn tại trong tab này và mất khi đóng tab. Hãy dùng thông tin giả và mật khẩu dành riêng cho demo.</p></aside>}
  </AuthLayout>;
}
