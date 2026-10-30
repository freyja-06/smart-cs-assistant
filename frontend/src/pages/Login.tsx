import { useState } from 'react';
import type { FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router-dom';
import { ArrowRight, Mail, FlaskConical, ShieldCheck, UserRound } from 'lucide-react';
import { login, MOCK_CREDENTIALS, MOCK_ADMIN_CREDENTIALS } from '../services/auth';
import { useAuthStore } from '../store/authStore';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';
import { validateLogin } from '../lib/authValidation';
import AuthLayout from '../components/AuthLayout';
import PasswordField from '../components/PasswordField';
import { errorBox, errorText, fieldLabel, inputShell, linkText, submitButton, textInput } from '../components/authStyles';
export default function Login() {
  const location = useLocation();
  const setSession = useAuthStore(state => state.setSession);
  const [email, setEmail] = useState(typeof location.state?.email === 'string' ? location.state.email : '');
  const [password, setPassword] = useState('');
  const [errors, setErrors] = useState<ReturnType<typeof validateLogin>>({});
  const mutation = useMutation({ mutationFn: login, onSuccess: setSession });
  function submit(event: FormEvent) {
    event.preventDefault();
    if (mutation.isPending) return;
    const next = validateLogin({ email, password });
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate({ email: email.trim(), password });
  }
  function fillDemo(admin: boolean) {
    const credentials = admin ? MOCK_ADMIN_CREDENTIALS : MOCK_CREDENTIALS;
    setEmail(credentials.email); setPassword(credentials.password); setErrors({}); mutation.reset();
  }
  return <AuthLayout kicker="CHÀO MỪNG TRỞ LẠI" title={<>Bắt đầu một ngày<br />làm việc hiệu quả.</>} description="Đăng nhập để tiếp tục vào không gian Smart CS.">
    <form onSubmit={submit} noValidate aria-busy={mutation.isPending}>
      <fieldset disabled={mutation.isPending} className="flex min-w-0 flex-col gap-5">
        <div><label htmlFor="email" className={fieldLabel}>Địa chỉ email</label><div className={inputShell}><Mail size={18} className="shrink-0 text-[#8c8f91]" /><input id="email" name="email" className={textInput} type="email" autoComplete="username" placeholder="ban@congty.com" required aria-invalid={!!errors.email} aria-describedby={errors.email ? 'email-error' : undefined} value={email} onChange={e => { setEmail(e.target.value); setErrors(state => ({ ...state, email: undefined })); mutation.reset(); }} /></div>{errors.email && <p id="email-error" className={errorText} role="alert">{errors.email}</p>}</div>
        <PasswordField id="password" label="Mật khẩu" value={password} onChange={value => { setPassword(value); setErrors(state => ({ ...state, password: undefined })); mutation.reset(); }} autoComplete="current-password" error={errors.password} />
        <Link className={`-mt-2 self-end text-sm ${linkText}`} to="/forgot-password" state={{ email, from: location.state?.from }}>Quên mật khẩu?</Link>
        {mutation.isError && <p className={errorBox} role="alert">{MOCK_AUTH_ENABLED ? mutation.error.message : 'Không thể đăng nhập. Kiểm tra tài khoản hoặc kết nối API.'}</p>}
        <button className={submitButton} disabled={mutation.isPending}>{mutation.isPending ? 'Đang đăng nhập…' : 'Đăng nhập'}<ArrowRight size={19} /></button>
      </fieldset>
    </form>
    <p className="mt-6 text-center text-[15px] text-[#6d747b]">Chưa có tài khoản? <Link className={linkText} to="/register" state={{ from: location.state?.from }}>Đăng ký ngay</Link></p>
    {MOCK_AUTH_ENABLED && <aside className="mt-6 rounded-xl border border-[#e3d9ce] bg-[#eee8e1] p-4"><div className="flex items-center justify-between gap-3"><strong className="flex items-center gap-2 text-[15px]"><FlaskConical size={17} /> Tài khoản trải nghiệm</strong><span className="rounded border border-[#c6b6a4] px-1.5 py-0.5 text-[10px] font-semibold tracking-widest text-[#6c5947]">DEMO</span></div><div className="mt-4 grid gap-3"><button type="button" disabled={mutation.isPending} className="flex min-h-12 items-center gap-3 rounded-lg border border-[#d4c6b5] bg-[#fffdfa] px-3 py-3 text-left hover:bg-[#f7f5f2]" onClick={() => fillDemo(false)}><UserRound size={20} className="shrink-0" /><span className="min-w-0"><strong className="block text-sm">Điền tài khoản khách hàng</strong><small className="block break-all text-xs text-[#6d747b]">{MOCK_CREDENTIALS.email} · {MOCK_CREDENTIALS.password}</small></span></button><button type="button" disabled={mutation.isPending} className="flex min-h-12 items-center gap-3 rounded-lg border border-[#d4c6b5] bg-[#fffdfa] px-3 py-3 text-left hover:bg-[#f7f5f2]" onClick={() => fillDemo(true)}><ShieldCheck size={20} className="shrink-0" /><span className="min-w-0"><strong className="block text-sm">Điền tài khoản quản trị</strong><small className="block break-all text-xs text-[#6d747b]">{MOCK_ADMIN_CREDENTIALS.email} · {MOCK_ADMIN_CREDENTIALS.password}</small></span></button></div></aside>}
  </AuthLayout>;
}
