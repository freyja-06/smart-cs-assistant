import { BrowserRouter, Link, NavLink, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import { ArrowRight, Check, ChevronRight, FlaskConical, LayoutDashboard, LogOut, MessageSquareText, Package, ShieldCheck, UserRound } from 'lucide-react';
import { useAuthStore } from './store/authStore';
import { MOCK_AUTH_ENABLED } from './lib/authMode';
import Login from './pages/Login';
import Register from './pages/Register';
import ForgotPassword from './pages/ForgotPassword';
import ProductList from './pages/ProductList';
import Chat from './pages/Chat';
import './auth.css';

function ProtectedLayout() {
  const token = useAuthStore(state => state.token);
  const user = useAuthStore(state => state.user);
  const logout = useAuthStore(state => state.logout);
  const location = useLocation();
  if (!token || !user) return <Navigate to="/login" replace state={{ from: location.pathname + location.search + location.hash }} />;
  return <div className={location.pathname === '/chat' ? 'workspace workspace-chat' : 'workspace'}>
    <aside className="sidebar">
      <Link className="brand brand-light" to="/" aria-label="Smart CS - Tổng quan"><span className="brand-symbol"><MessageSquareText size={23} /></span><span>smart<span className="brand-accent">cs.</span><small>TEAM WORKSPACE</small></span></Link>
      <span className="nav-label">KHÔNG GIAN LÀM VIỆC</span>
      <nav aria-label="Điều hướng chính"><NavLink to="/" end><LayoutDashboard size={19} /> Tổng quan</NavLink><NavLink to="/chat"><MessageSquareText size={19} /> Chat AI</NavLink><NavLink to="/products"><Package size={19} /> Sản phẩm</NavLink></nav>
      <div className="sidebar-note"><MessageSquareText size={24} /><p>Mỗi kết nối,<br />một trải nghiệm tốt hơn.</p><span>SMART CUSTOMER SUPPORT</span></div>
      <div className="sidebar-account"><span className="avatar">{user.full_name.charAt(0).toUpperCase()}</span><div><strong>{user.full_name}</strong><small>{user.role}</small></div><button onClick={logout} className="icon-button" aria-label="Đăng xuất" title="Đăng xuất"><LogOut size={19} /></button></div>
    </aside>
    <div className="workspace-body"><header className="workspace-header"><div className="breadcrumb">Không gian làm việc <ChevronRight size={14} /><strong>{location.pathname === '/chat' ? 'Chat AI' : location.pathname === '/products' ? 'Sản phẩm' : 'Tổng quan'}</strong></div><span className="mode-badge"><span className="status-dot" />{MOCK_AUTH_ENABLED ? 'Chế độ trải nghiệm' : 'Đã đăng nhập'}</span></header><Outlet /><footer className="workspace-footer">Smart CS Assistant <span>Chăm sóc tốt hơn. Kết nối bền lâu.</span></footer></div>
  </div>;
}
function Home() {
  const user = useAuthStore(state => state.user);
  return <main className="dashboard">
    <div className="page-heading"><div><span className="section-kicker">KHÔNG GIAN CỦA BẠN</span><h1>Chào {user?.full_name} <span className="greeting-dot">.</span></h1><p>Mọi thứ đã sẵn sàng cho một ngày làm việc hiệu quả.</p></div><span className="outline-badge"><ShieldCheck size={16} /> Phiên đăng nhập đang hoạt động</span></div>
    <section className="welcome-banner"><div><span className="eyebrow">SMART CUSTOMER SUPPORT</span><h2>Chăm sóc khách hàng.<br /><span>Bắt đầu từ sự thấu hiểu.</span></h2><p>Truy cập thông tin sản phẩm và chuẩn bị những câu trả lời hữu ích cho khách hàng của bạn.</p><Link className="sand-button" to="/chat">Bắt đầu chat với trợ lý <ArrowRight size={17} /></Link></div><div className="banner-art" aria-hidden="true"><div className="orbit orbit-one" /><div className="orbit orbit-two" /><div className="art-icon art-icon-main"><MessageSquareText size={47} strokeWidth={1.3} /></div><div className="art-icon art-icon-small"><Check size={25} /></div><span className="art-caption">BETTER TOGETHER.</span></div></section>
    <div className="dashboard-grid"><section className="surface-card"><div className="card-heading"><span className="tile-icon"><UserRound size={20} /></span><h2>Thông tin tài khoản</h2><span className="subtle-badge">CÁ NHÂN</span></div><dl className="account-details"><div><dt>Họ và tên</dt><dd>{user?.full_name}</dd></div><div><dt>Email</dt><dd>{user?.email}</dd></div><div><dt>Vai trò</dt><dd><span className="role-badge">{user?.role}</span></dd></div></dl></section>
    <section className="surface-card quick-access"><div className="card-heading"><span className="tile-icon"><Package size={20} /></span><h2>Truy cập nhanh</h2></div><p>Tìm thông tin cần thiết, ngay khi bạn cần.</p><Link className="quick-link" to="/products"><span><strong>Danh mục sản phẩm</strong><small>Tra cứu thông tin và mô tả sản phẩm</small></span><ArrowRight size={20} /></Link><div className="connection-note"><span className="status-dot" />{MOCK_AUTH_ENABLED ? 'Dữ liệu sản phẩm cần kết nối API.' : 'Dữ liệu được tải từ hệ thống sản phẩm.'}</div></section></div>
    {MOCK_AUTH_ENABLED && <aside className="workspace-notice"><FlaskConical size={20} /><div><strong>Bạn đang ở không gian trải nghiệm</strong><p>Thử đăng nhập, tải lại trang và đăng xuất. Thông tin tài khoản hiện tại là dữ liệu demo.</p></div><span className="subtle-badge">DEMO</span></aside>}
  </main>;
}
export default function App() {
  return <BrowserRouter><Routes><Route path="/login" element={<Login />} /><Route path="/register" element={<Register />} /><Route path="/forgot-password" element={<ForgotPassword />} /><Route element={<ProtectedLayout />}><Route index element={<Home />} /><Route path="/products" element={<ProductList />} /><Route path="/chat" element={<Chat />} /></Route><Route path="*" element={<Navigate to="/" replace />} /></Routes></BrowserRouter>;
}
