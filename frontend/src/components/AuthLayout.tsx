import type { ReactNode } from 'react';
import { NavLink, Navigate, useLocation } from 'react-router-dom';
import { Check, MessageSquareText, ShieldCheck, Sparkles } from 'lucide-react';
import { useAuthStore } from '../store/authStore';

interface Props { kicker: string; title: ReactNode; description: string; children: ReactNode }
function authDestination(from: unknown): string {
  if (typeof from !== 'string' || !from.startsWith('/') || from.startsWith('//') || from.includes('\\')) return '/';
  return /^\/(login|register|forgot-password)(\/|\?|#|$)/.test(from) ? '/' : from;
}
export default function AuthLayout({ kicker, title, description, children }: Props) {
  const token = useAuthStore(state => state.token);
  const location = useLocation();
  if (token) return <Navigate to={authDestination(location.state?.from)} replace />;
  const navigationState = { from: authDestination(location.state?.from) };
  return <main className="login-page">
    <section className="login-story" aria-label="Giới thiệu Smart CS">
      <div className="brand brand-light"><span className="brand-symbol"><MessageSquareText size={23} /></span><span>smart<span className="brand-accent">cs.</span><small>CUSTOMER SUPPORT WORKSPACE</small></span></div>
      <div className="story-content">
        <span className="eyebrow"><span className="small-line" /> KẾT NỐI TỪ SỰ THẤU HIỂU</span>
        <h1>Hỗ trợ tận tâm.<br /><span>Kết nối thông minh.</span></h1>
        <p>Một không gian làm việc tập trung, để mỗi cuộc trò chuyện đều mang đến trải nghiệm tốt hơn.</p>
        <div className="conversation-art" aria-hidden="true">
          <div className="art-topline"><span className="art-dots">● ● ●</span><span>MỘT TRẢI NGHIỆM LIỀN MẠCH</span></div>
          <div className="art-message"><span className="mini-avatar">KH</span><div><strong>Khách hàng</strong><p>Mình cần tìm hiểu thêm về sản phẩm.</p></div></div>
          <div className="art-reply"><Sparkles size={19} /><div><strong>Smart CS Assistant</strong><p>Luôn sẵn sàng để hỗ trợ bạn.</p><span className="art-tag"><Check size={12} /> Thấu hiểu. Giải đáp. Đồng hành.</span></div></div>
        </div>
      </div>
      <div className="story-footer"><span>CONVERSATIONS THAT MATTER.</span><span className="palette-dots"><i /><i /><i /><i /></span></div>
    </section>
    <section className="login-form-panel">
      <nav className="auth-navigation" aria-label="Tài khoản">
        <NavLink to="/login" state={navigationState}>Đăng nhập</NavLink>
        <NavLink to="/register" state={navigationState}>Đăng ký</NavLink>
      </nav>
      <div className="login-form-content">
        <span className="section-kicker">{kicker}</span>
        <h2>{title}</h2>
        <p className="form-intro">{description}</p>
        {children}
        <p className="login-security"><ShieldCheck size={16} /> Không gian làm việc dành riêng cho đội ngũ.</p>
      </div>
      <footer className="login-footer"><span>Smart CS Assistant</span><span>Designed for better connections.</span></footer>
    </section>
  </main>;
}
