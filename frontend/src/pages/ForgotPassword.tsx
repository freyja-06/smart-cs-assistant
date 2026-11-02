import { useState } from 'react';
import type { FormEvent } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Link, useLocation } from 'react-router-dom';
import { ArrowLeft, ArrowRight, Mail, MailCheck } from 'lucide-react';
import AuthLayout from '../components/AuthLayout';
import { requestPasswordReset } from '../services/auth';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';

export default function ForgotPassword() {
  const location = useLocation();
  const [email, setEmail] = useState(typeof location.state?.email === 'string' ? location.state.email : '');
  const mutation = useMutation({ mutationFn: requestPasswordReset });
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!mutation.isPending) mutation.mutate({ email: email.trim() });
  }
  return <AuthLayout kicker="LẤY LẠI QUYỀN TRUY CẬP" title="Quên mật khẩu?" description="Nhập email đăng ký của bạn để yêu cầu hướng dẫn đặt lại mật khẩu.">
    {!MOCK_AUTH_ENABLED ? <p className="form-error" role="status">Chức năng khôi phục mật khẩu hiện chưa khả dụng. Vui lòng liên hệ quản trị viên.</p> : mutation.isSuccess ? <section className="auth-success" role="status"><span className="success-icon"><MailCheck size={30} /></span><h3>{MOCK_AUTH_ENABLED ? 'Đã mô phỏng yêu cầu' : 'Yêu cầu đã được tiếp nhận'}</h3><p>{MOCK_AUTH_ENABLED ? 'Đây là bản demo: hệ thống không gửi email và chưa thay đổi mật khẩu của bạn.' : 'Nếu email này được liên kết với một tài khoản, bạn sẽ nhận được hướng dẫn đặt lại mật khẩu. Hãy kiểm tra cả thư mục spam.'}</p><button type="button" className="secondary-button" onClick={() => mutation.reset()}>Nhập email khác</button></section> :
    <form className="login-form" onSubmit={submit} aria-busy={mutation.isPending}>
      <label htmlFor="recovery-email">Địa chỉ email</label>
      <div className="input-wrap"><Mail size={18} /><input id="recovery-email" name="email" type="email" autoComplete="email" placeholder="ban@congty.com" required value={email} onChange={event => setEmail(event.target.value)} /></div>
      {mutation.isError && <p className="form-error" role="alert">{mutation.error.message}</p>}
      <button className="primary-button login-submit" disabled={mutation.isPending}>{mutation.isPending ? 'Đang gửi yêu cầu…' : 'Gửi yêu cầu khôi phục'}<ArrowRight size={19} /></button>
    </form>}
    <Link className="auth-back-link" to="/login" state={{ email, from: location.state?.from }}><ArrowLeft size={17} /> Quay lại đăng nhập</Link>
    {!mutation.isSuccess && MOCK_AUTH_ENABLED && <aside className="demo-box"><div className="demo-heading"><strong>Khôi phục dùng thử</strong><span className="subtle-badge">DEMO</span></div><p>Bạn có thể thử gửi yêu cầu. Email khôi phục thật sẽ hoạt động khi kết nối backend.</p></aside>}
  </AuthLayout>;
}
