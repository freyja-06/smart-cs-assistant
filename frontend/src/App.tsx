import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import ProtectedRoute, { RoleHomeRedirect } from './components/ProtectedRoute';
import AdminLayout from './layouts/AdminLayout';
import CustomerLayout from './layouts/CustomerLayout';
import Login from './pages/Login';
import Register from './pages/Register';
import ForgotPassword from './pages/ForgotPassword';
import Chat from './pages/Chat';
import ProductList from './pages/ProductList';
import Home from './pages/Home';
import MyTickets from './pages/MyTickets';
import AdminProducts from './pages/admin/AdminProducts';
import AdminDocuments from './pages/admin/AdminDocuments';
import AdminTickets from './pages/admin/AdminTickets';
import './auth.css';

export function AppRoutes() {
  return <Routes>
    <Route path="/login" element={<Login />} />
    <Route path="/register" element={<Register />} />
    <Route path="/forgot-password" element={<ForgotPassword />} />
    <Route element={<ProtectedRoute allowedRoles={['admin']} />}>
      <Route path="/admin" element={<AdminLayout />}>
        <Route index element={<Navigate to="/admin/products" replace />} />
        <Route path="chat" element={<Chat />} />
        <Route path="products" element={<AdminProducts />} />
        <Route path="documents" element={<AdminDocuments />} />
        <Route path="tickets" element={<AdminTickets />} />
        <Route path="*" element={<Navigate to="/admin/products" replace />} />
      </Route>
    </Route>
    <Route element={<ProtectedRoute allowedRoles={['user']} />}>
      <Route element={<CustomerLayout />}>
        <Route path="/chat" element={<Chat />} />
        <Route path="/my-tickets" element={<MyTickets />} />
        <Route path="/products" element={<ProductList />} />
        <Route path="/overview" element={<Home />} />
      </Route>
    </Route>
    <Route path="/" element={<RoleHomeRedirect />} />
    <Route path="*" element={<RoleHomeRedirect />} />
  </Routes>;
}
export default function App() { return <BrowserRouter><AppRoutes /></BrowserRouter>; }
