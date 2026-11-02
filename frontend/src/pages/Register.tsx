import { useState } from 'react';
import type { FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Mail, UserRound } from 'lucide-react';
import AuthLayout from '../components/AuthLayout';
import PasswordField from '../components/PasswordField';
import { errorBox, errorText, fieldLabel, inputShell, linkText, submitButton, textInput } from '../components/authStyles';
import { validateRegistration } from '../lib/authValidation';
import { register } from '../services/auth';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';
export default function Register() {
  const location = useLocation();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmation, setConfirmation] = useState('');
  const [errors, setErrors] = useState<ReturnType<typeof validateRegistration>>({});
  const mutation = useMutation({ mutationFn: register, onSuccess: () => { setPassword(''); setConfirmation(''); } });
  function clearError(key: keyof typeof errors) { setErrors(state => ({ ...state, [key]: undefined })); mutation.reset(); }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (mutation.isPending) return;
    const next = validateRegistration({ full_name: name, email, password }, confirmation);
    setErrors(next);
    if (!Object.keys(next).length) mutation.mutate({ full_name: name.trim(), email: email.trim(), password });
  }
  const loginState = { email: mutation.variables?.email ?? email, from: location.state?.from };
  return <AuthLayout kicker="CÙNG BẮT ĐẦU" title="Tạo tài khoản của bạn." description="Đăng ký tài khoản khách hàng để trò chuyện và theo dõi yêu cầu hỗ trợ.">
    {mutation.isSuccess ? <section className="flex flex-col items-center gap-4 rounded-xl border border-[#dacebf] bg-[#eee8e1] px-5 py-6 text-center" role="status"><span className="grid size-16 place-items-center rounded-2xl bg-[#fffdfa]"><CheckCircle2 size={30} /></span><h3 className="text-xl font-semibold">Đăng ký thành công</h3><p className="text-base leading-7 text-[#625e58]">{MOCK_AUTH_ENABLED ? 'Tài khoản khách hàng demo đã sẵn sàng. Bạn có thể đăng nhập trong tab này.' : 'Tài khoản đã được tạo. Bạn có thể đăng nhập để tiếp tục.'}</p><Link className={submitButton} to="/login" state={loginState}>Đến trang đăng nhập <ArrowRight size={18} /></Link></section> : <>
      <form onSubmit={submit} noValidate aria-busy={mutation.isPending}><fieldset disabled={mutation.isPending} className="flex min-w-0 flex-col gap-5">
        <div><label htmlFor="full-name" className={fieldLabel}>Họ và tên</label><div className={inputShell}><UserRound size={18} className="shrink-0 text-[#8c8f91]" /><input id="full-name" name="full_name" className={textInput} autoComplete="name" placeholder="Nguyễn Văn An" required maxLength={255} value={name} aria-invalid={!!errors.full_name} aria-describedby={errors.full_name ? 'name-error' : undefined} onChange={e => { setName(e.target.value); clearError('full_name'); }} /></div>{errors.full_name && <p id="name-error" className={errorText} role="alert">{errors.full_name}</p>}</div>
        <div><label htmlFor="register-email" className={fieldLabel}>Địa chỉ email</label><div className={inputShell}><Mail size={18} className="shrink-0 text-[#8c8f91]" /><input id="register-email" name="email" className={textInput} type="email" autoComplete="email" placeholder="ban@congty.com" required value={email} aria-invalid={!!errors.email} aria-describedby={errors.email ? 'register-email-error' : undefined} onChange={e => { setEmail(e.target.value); clearError('email'); }} /></div>{errors.email && <p id="register-email-error" className={errorText} role="alert">{errors.email}</p>}</div>
        <div><PasswordField id="new-password" label="Mật khẩu" value={password} onChange={value => { setPassword(value); clearError('password'); }} minLength={8} describedBy="password-hint" error={errors.password} /><p className="mt-2 text-[13px] text-[#6d747b]" id="password-hint">Sử dụng từ 8 đến 72 ký tự.</p></div>
        <PasswordField id="confirm-password" label="Xác nhận mật khẩu" value={confirmation} onChange={value => { setConfirmation(value); clearError('confirmation'); }} minLength={8} error={errors.confirmation} />
        {mutation.isError && <p className={errorBox} role="alert">{mutation.error.message}</p>}
        <button className={submitButton} disabled={mutation.isPending}>{mutation.isPending ? 'Đang tạo tài khoản…' : 'Tạo tài khoản'}<ArrowRight size={19} /></button>
      </fieldset></form>
      <p className="mt-6 text-center text-[15px] text-[#6d747b]">Đã có tài khoản? <Link className={linkText} to="/login" state={loginState}>Đăng nhập</Link></p>
    </>}
    {MOCK_AUTH_ENABLED && <aside className="mt-6 rounded-xl border border-[#e3d9ce] bg-[#eee8e1] p-4"><div className="flex justify-between gap-3"><strong className="text-[15px]">Đăng ký dùng thử</strong><span className="text-xs tracking-widest text-[#6c5947]">DEMO</span></div><p className="mt-2 text-sm leading-6 text-[#72695f]">Tài khoản thử chỉ tồn tại trong tab này và mất khi đóng tab. Hãy dùng thông tin giả và mật khẩu dành riêng cho demo.</p></aside>}
  </AuthLayout>;
}
