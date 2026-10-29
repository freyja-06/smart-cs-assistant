import { Link } from 'react-router-dom';
import { ArrowRight, FlaskConical, MessageSquareText, ShieldCheck, Ticket, UserRound } from 'lucide-react';
import { useAuthStore } from '../store/authStore';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';

export default function Home() {
  const user = useAuthStore(state => state.user);
  const initials = user?.full_name.trim().split(/\s+/).slice(-2).map(part => part[0]).join('').toUpperCase();
  return <main className="dashboard">
    <div className="page-heading">
      <div><span className="section-kicker">THÔNG TIN CÁ NHÂN</span><h1>Tài khoản của tôi</h1><p>Thông tin tài khoản và các tiện ích hỗ trợ dành cho bạn.</p></div>
    </div>
    <section className="overflow-hidden rounded-2xl border border-[#e4ddd4] bg-[#fffdfa]" aria-labelledby="profile-heading">
      <div className="grid grid-cols-[auto_minmax(0,1fr)] items-center gap-x-5 gap-y-3 border-b sm:flex sm:flex-wrap sm:gap-5 border-[#eee9e2] bg-[#f1ece5] p-6 sm:p-8">
        <span className="grid size-16 shrink-0 place-items-center rounded-2xl bg-[#314053] text-xl font-semibold text-[#e0d7cd]" aria-hidden="true">{initials || <UserRound size={28} />}</span>
        <div className="min-w-0 flex-1"><h2 id="profile-heading" className="break-words text-2xl font-semibold text-[#243245]">{user?.full_name}</h2><p className="mt-1 break-all text-base text-[#6d747b]">{user?.email}</p></div>
        <span className="col-start-2 justify-self-start rounded-full border border-[#d9cbbd] bg-[#fffdfa] px-4 py-1.5 text-sm font-medium text-[#79644e]">Khách hàng</span>
      </div>
      <div className="p-6 sm:p-8">
        <h3 className="text-lg font-semibold">Thông tin tài khoản</h3>
        <dl className="mt-5 grid gap-6 sm:grid-cols-2 xl:grid-cols-3">
          <div className="min-w-0"><dt className="text-sm text-[#6d747b]">Họ và tên</dt><dd className="mt-2 break-words text-base font-medium">{user?.full_name}</dd></div>
          <div className="min-w-0"><dt className="text-sm text-[#6d747b]">Địa chỉ email</dt><dd className="mt-2 break-all text-base font-medium">{user?.email}</dd></div>
          <div><dt className="text-sm text-[#6d747b]">Vai trò</dt><dd className="mt-2 text-base font-medium">Khách hàng</dd></div>
        </dl>
        <p className="mt-7 flex items-center gap-2 border-t border-[#eee9e2] pt-5 text-sm text-[#6d747b]"><ShieldCheck size={18} className="shrink-0 text-[#79644e]" /> Bạn đang đăng nhập vào tài khoản này.</p>
      </div>
    </section>
    <section className="mt-8" aria-labelledby="support-heading">
      <h2 id="support-heading" className="text-lg font-semibold">Bạn cần hỗ trợ?</h2>
      <div className="mt-4 grid gap-4 md:grid-cols-2">
        <Link to="/chat" className="group flex items-center gap-4 rounded-xl border border-[#e4ddd4] bg-[#fffdfa] p-5 transition-colors hover:bg-[#eee8e1]">
          <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-[#eee8e1] text-[#79644e]"><MessageSquareText size={22} /></span>
          <span className="min-w-0 flex-1"><strong className="block text-base font-semibold">Chat với trợ lý</strong><span className="mt-1 block text-sm text-[#6d747b]">Giải đáp thắc mắc về thiết bị của bạn.</span></span><ArrowRight size={18} className="shrink-0 text-[#79644e]" />
        </Link>
        <Link to="/my-tickets" className="group flex items-center gap-4 rounded-xl border border-[#e4ddd4] bg-[#fffdfa] p-5 transition-colors hover:bg-[#eee8e1]">
          <span className="grid size-11 shrink-0 place-items-center rounded-xl bg-[#eee8e1] text-[#79644e]"><Ticket size={22} /></span>
          <span className="min-w-0 flex-1"><strong className="block text-base font-semibold">Phiếu hỗ trợ của tôi</strong><span className="mt-1 block text-sm text-[#6d747b]">Đi đến không gian yêu cầu hỗ trợ.</span></span><ArrowRight size={18} className="shrink-0 text-[#79644e]" />
        </Link>
      </div>
    </section>
    {MOCK_AUTH_ENABLED && <p className="mt-6 flex items-start gap-2 text-sm leading-6 text-[#82705c]"><FlaskConical size={17} className="mt-1 shrink-0" /> Bạn đang dùng tài khoản trải nghiệm. Thông tin hiển thị là dữ liệu demo.</p>}
  </main>;
}
