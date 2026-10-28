import { Navigate, Outlet, useLocation } from 'react-router-dom';
import { useAuthStore } from '../store/authStore';
import { isUser } from '../types/auth';
import type { Role } from '../types/auth';
import { roleHome } from '../lib/permissions';

export default function ProtectedRoute({ allowedRoles }: { allowedRoles?: readonly Role[] }) {
  const token = useAuthStore(state => state.token);
  const user = useAuthStore(state => state.user);
  const location = useLocation();
  if (!token || !isUser(user)) {
    return <Navigate to="/login" replace state={{ from: location.pathname + location.search + location.hash }} />;
  }
  if (allowedRoles && !allowedRoles.includes(user.role)) return <Navigate to={roleHome(user.role)} replace />;
  return <Outlet />;
}
export function RoleHomeRedirect() {
  const token = useAuthStore(state => state.token);
  const user = useAuthStore(state => state.user);
  return <Navigate to={token && isUser(user) ? roleHome(user.role) : '/login'} replace />;
}
