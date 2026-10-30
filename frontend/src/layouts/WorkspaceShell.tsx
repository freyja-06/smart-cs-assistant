import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { ChevronRight, FlaskConical, LogOut, MessageSquareText, ShieldCheck } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { useAuthStore } from '../store/authStore';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';
import type { Role } from '../types/auth';
import { roleHome } from '../lib/permissions';

export interface NavigationItem { to: string; label: string; icon: LucideIcon }
export default function WorkspaceShell({ role, navigation }: { role: Role; navigation: NavigationItem[] }) {
  const user = useAuthStore(state => state.user);
  const logout = useAuthStore(state => state.logout);
  const location = useLocation();
  const isAdmin = role === 'admin';
  const pathname = location.pathname.replace(/\/+$/, '') || '/';
  const isChat = ['/chat', '/admin/chat'].includes(pathname);
  const active = navigation.find(item => item.to === pathname)?.label ?? 'Không gian làm việc';
  if (!user) return null;
  return <div className={isChat ? 'workspace workspace-chat' : 'workspace'}>
    <aside className="sidebar" aria-label={isAdmin ? 'Khu vực quản trị' : 'Khu vực khách hàng'}>
      <Link className="brand brand-light" to={roleHome(role)} aria-label="Smart CS - Trang chính"><span className="brand-symbol">{isAdmin ? <ShieldCheck size={23} /> : <MessageSquareText size={23} />}</span><span>smart<span className="brand-accent">cs.</span><small>{isAdmin ? 'ADMIN WORKSPACE' : 'CUSTOMER WORKSPACE'}</small></span></Link>
      <span className="nav-label">{isAdmin ? 'QUẢN TRỊ HỆ THỐNG' : 'KHÔNG GIAN CỦA BẠN'}</span>
      <nav aria-label={isAdmin ? 'Điều hướng quản trị' : 'Điều hướng khách hàng'}>{navigation.map(({ to, label, icon: Icon }) => <NavLink to={to} end key={to}><Icon size={19} /> {label}</NavLink>)}</nav>
      <div className="sidebar-note">{isAdmin ? <ShieldCheck size={24} /> : <MessageSquareText size={24} />}<p>{isAdmin ? <>Tri thức chính xác.<br />Hỗ trợ tận tâm.</> : <>Mỗi kết nối,<br />một trải nghiệm tốt hơn.</>}</p><span>{isAdmin ? 'QUẢN TRỊ VIÊN' : 'CHĂM SÓC KHÁCH HÀNG'}</span></div>
      <div className="sidebar-account"><span className="avatar">{user.full_name.charAt(0).toUpperCase()}</span><div><strong>{user.full_name}</strong><small>{isAdmin ? 'Quản trị viên' : 'Khách hàng'}</small></div><button onClick={logout} className="icon-button" aria-label="Đăng xuất" title="Đăng xuất"><LogOut size={19} /></button></div>
    </aside>
    <div className="workspace-body">
      {!isChat && <header className="workspace-header"><div className="breadcrumb">{isAdmin ? 'Quản trị' : 'Khách hàng'} <ChevronRight size={14} /><strong>{active}</strong></div><span className="mode-badge">{MOCK_AUTH_ENABLED ? <FlaskConical size={14} /> : <ShieldCheck size={14} />}{MOCK_AUTH_ENABLED ? 'Chế độ trải nghiệm' : isAdmin ? 'Quản trị viên' : 'Khách hàng'}</span></header>}
      <Outlet />
      <footer className="workspace-footer">Smart CS Assistant <span>Chăm sóc tốt hơn. Kết nối bền lâu.</span></footer>
    </div>
  </div>;
}
