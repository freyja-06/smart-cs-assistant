import { FileText, Package, Ticket } from 'lucide-react';
import WorkspaceShell from './WorkspaceShell';
const navigation = [
  { to: '/admin/products', label: 'Sản phẩm', icon: Package },
  { to: '/admin/documents', label: 'Kho tài liệu', icon: FileText },
  { to: '/admin/tickets', label: 'Phiếu hỗ trợ', icon: Ticket },
];
export default function AdminLayout() { return <WorkspaceShell role="admin" navigation={navigation} />; }
