import { UserRound, MessageSquareText, Package, Ticket } from 'lucide-react';
import WorkspaceShell from './WorkspaceShell';
const navigation = [
  { to: '/chat', label: 'Chat AI', icon: MessageSquareText },
  { to: '/my-tickets', label: 'Phiếu của tôi', icon: Ticket },
  { to: '/products', label: 'Sản phẩm', icon: Package },
  { to: '/overview', label: 'Tài khoản', icon: UserRound },
];
export default function CustomerLayout() { return <WorkspaceShell role="user" navigation={navigation} />; }
