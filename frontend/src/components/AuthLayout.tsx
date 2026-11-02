import { useEffect, type ReactNode } from 'react';
import { NavLink, Navigate, useLocation } from 'react-router-dom';
import { Check, MessageSquareText, ShieldCheck, Sparkles } from 'lucide-react';
import { useAuthStore } from '../store/authStore';
import { isUser } from '../types/auth';
import { postLoginDestination } from '../lib/permissions';

interface Props { kicker: string; title: ReactNode; description: string; children: ReactNode }
export default function AuthLayout({ kicker, title, description, children }: Props) {
  const token = useAuthStore(state => state.token);
  const user = useAuthStore(state => state.user);
  const logout = useAuthStore(state => state.logout);
  const location = useLocation();
  const hasValidToken = typeof token === 'string' && token.trim() !== '';
  const hasValidUser = isUser(user);

  useEffect(() => {
      if (hasValidToken !== hasValidUser || (token !== null && !hasValidToken) || (user !== null && !hasValidUser)) {
        logout();
      }
    }, [hasValidToken, hasValidUser, token, user, logout]);

    if (hasValidToken && hasValidUser) {
      return <Navigate to={postLoginDestination(user.role, location.state?.from)} replace />;
    }


  if (token && isUser(user)) return <Navigate to={postLoginDestination(user.role, location.state?.from)} replace />;
  return <main className="grid min-h-svh bg-[#f7f5f2] p-3 text-[#243245] min-[900px]:grid-cols-2 max-sm:p-0">
    <section className="flex flex-col overflow-hidden rounded-2xl bg-[#314053] p-8 text-[#f7f5f2] xl:p-12 max-sm:rounded-none max-sm:p-6" aria-label="Giới thiệu Smart CS">
      <div className="flex items-center gap-3"><span className="grid size-11 place-items-center rounded-xl border border-[#cfb69d]/40 text-[#cfb69d]"><MessageSquareText size={24} /></span><div><strong className="text-3xl tracking-tight">smart<span className="text-[#cfb69d]">cs.</span></strong><small className="mt-1 block text-[10px] tracking-[.15em] text-[#c7cbd1]">CUSTOMER SUPPORT WORKSPACE</small></div></div>
      <div className="my-auto py-12 max-sm:pb-2 max-sm:pt-7">
        <span className="flex items-center gap-3 text-xs font-semibold tracking-widest text-[#cfb69d] max-sm:text-[10px]"><span className="h-px w-6 bg-[#cfb69d]" /> KẾT NỐI TỪ SỰ THẤU HIỂU</span>
        <h1 className="mb-5 mt-6 text-4xl font-medium leading-tight tracking-tight xl:text-5xl max-sm:mb-0 max-sm:mt-4 max-sm:text-3xl">Hỗ trợ tận tâm.<br /><span className="text-[#cfb69d]">Kết nối thông minh.</span></h1>
        <p className="max-w-md text-base leading-8 text-[#c9ced4] max-sm:hidden">Một không gian làm việc tập trung, để mỗi cuộc trò chuyện đều mang đến trải nghiệm tốt hơn.</p>
        <div className="mt-9 max-w-md -rotate-2 rounded-xl border border-white/15 bg-[#243245]/40 p-5 max-[900px]:hidden" aria-hidden="true">
          <div className="mb-6 flex justify-between gap-3 text-[10px] tracking-widest text-[#c7cbd1]"><span className="text-[#cfb69d]">● ● ●</span><span>MỘT TRẢI NGHIỆM LIỀN MẠCH</span></div>
          <div className="flex items-center gap-3"><span className="grid size-9 shrink-0 place-items-center rounded-full bg-[#e0d7cd] text-xs text-[#243245]">KH</span><div><strong className="text-sm">Khách hàng</strong><p className="mt-1 text-sm text-[#c9ced4]">Mình cần tìm hiểu thêm về sản phẩm.</p></div></div>
          <div className="ml-6 mt-5 flex gap-3 rounded-xl bg-[#e0d7cd] p-4 text-[#243245]"><Sparkles size={20} className="mt-1 shrink-0" /><div><strong className="text-sm">Smart CS Assistant</strong><p className="mt-2 text-sm">Luôn sẵn sàng để hỗ trợ bạn.</p><span className="mt-4 flex items-center gap-1 text-xs text-[#645d54]"><Check size={13} /> Thấu hiểu. Giải đáp. Đồng hành.</span></div></div>
        </div>
      </div>
      <div className="flex items-center justify-between gap-4 text-[11px] tracking-widest text-[#bfc6ce] max-[900px]:hidden"><span>CONVERSATIONS THAT MATTER.</span><span className="flex gap-1.5"><i className="size-2.5 rounded-full bg-[#cfb69d]" /><i className="size-2.5 rounded-full bg-[#e0d7cd]" /><i className="size-2.5 rounded-full bg-[#f7f5f2]" /></span></div>
    </section>
    <section className="flex flex-col px-7 py-6 xl:px-12">
      <nav className="flex justify-end gap-2 max-sm:justify-center" aria-label="Tài khoản">
        {['/login', '/register'].map((path, index) => <NavLink key={path} to={path} state={{ from: location.state?.from }} className={({ isActive }) => `inline-flex min-h-11 items-center justify-center rounded-lg px-5 py-2 text-[15px] font-semibold transition-colors max-sm:flex-1 ${isActive ? 'bg-[#243245] text-[#f7f5f2]' : 'text-[#6d747b] hover:bg-[#eee8e1] hover:text-[#243245]'}`}>{index === 0 ? 'Đăng nhập' : 'Đăng ký'}</NavLink>)}
      </nav>
      <div className="mx-auto my-auto w-full max-w-[440px] py-10 leading-relaxed">
        <span className="text-xs font-semibold tracking-[.15em] text-[#82694f]">{kicker}</span>
        <h2 className="mb-4 mt-4 text-4xl font-semibold leading-tight tracking-tight max-sm:text-3xl">{title}</h2>
        <p className="mb-7 text-base leading-7 text-[#6d747b]">{description}</p>
        {children}
        <p className="mt-6 flex items-start justify-center gap-2 text-center text-[13px] leading-6 text-[#77766f]"><ShieldCheck size={16} className="mt-1 shrink-0" /> Không gian làm việc dành riêng cho đội ngũ.</p>
      </div>
      <footer className="flex flex-wrap justify-between gap-3 text-xs leading-6 text-[#77766f]"><span>Smart CS Assistant</span><span>Designed for better connections.</span></footer>
    </section>
  </main>;
}
