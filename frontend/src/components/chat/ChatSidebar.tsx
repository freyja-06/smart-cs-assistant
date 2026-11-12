import { useState, useRef, useEffect } from 'react';
import { Plus, Pencil, Trash2 } from 'lucide-react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { getConversations, renameConversation, deleteConversation, type Conversation } from '../../services/conversations';
import { useChatStore } from '../../store/chatStore';
export default function ChatSidebar({ owner, busy, onSelect }: { owner: string; busy: boolean; onSelect: (id: string | null) => void }) {
  const active = useChatStore(state => state.activeConversations[owner] ?? null);
  const client = useQueryClient();
  const key = ['conversations', owner];
  const list = useQuery({ queryKey: key, queryFn: ({ signal }) => getConversations(signal) });
  const [action, setAction] = useState<{ row: Conversation; kind: 'rename' | 'delete' } | null>(null);
  const [title, setTitle] = useState('');
  const [notice, setNotice] = useState('');
  const dialog = useRef<HTMLDialogElement>(null);
  const mutation = useMutation({
    mutationFn: async () => {
      if (!action) return;
      if (action.kind === 'rename') await renameConversation(action.row.id, title.trim());
      else await deleteConversation(action.row.id);
    },
    onSuccess: async () => {
      if (!action) return;
      await client.cancelQueries({ queryKey: key });
      client.setQueryData<Conversation[]>(key, rows => (rows ?? []).flatMap(row => row.id !== action.row.id ? [row] : action.kind === 'delete' ? [] : [{ ...row, title: title.trim() }]));
      client.removeQueries({ queryKey: ['conversation-messages', owner, action.row.id] });
      if (action.kind === 'delete' && active === action.row.id) onSelect(null);
      setNotice(action.kind === 'delete' ? 'Đã xóa cuộc trò chuyện.' : 'Đã đổi tên cuộc trò chuyện.');
      setAction(null);
      void client.invalidateQueries({ queryKey: key });
    },
  });
  useEffect(() => { if (action) dialog.current?.showModal(); }, [action]);
  function open(row: Conversation, kind: 'rename' | 'delete') { mutation.reset(); setTitle(row.title); setAction({ row, kind }); }
  return <aside className="conversation-sidebar" aria-label="Lịch sử hội thoại">
    <button className="primary-button" disabled={busy || !!action} onClick={() => onSelect(null)}><Plus size={18} /> Cuộc trò chuyện mới</button>
    <h2>Cuộc trò chuyện</h2>
    {busy && <p role="status">Đang xử lý, vui lòng chờ trước khi chuyển phiên.</p>}
    {list.isPending && <p role="status">Đang tải hội thoại…</p>}
    {list.isError && <div role="alert">Không tải được hội thoại.<button onClick={() => void list.refetch()}>Thử lại</button></div>}
    {!list.isPending && !list.isError && !list.data?.length && <p>Chưa có cuộc trò chuyện.</p>}
    <ul>{list.data?.map(row => <li key={row.id} className={active === row.id ? 'is-active' : ''}>
      <button className="conversation-title" disabled={busy || !!action} aria-current={active === row.id ? 'page' : undefined} onClick={() => onSelect(row.id)} title={row.title}>{row.title || 'Cuộc trò chuyện mới'}</button>
      <details><summary aria-label={'Thao tác ' + row.title}>•••</summary><div className="conversation-actions">
        <button disabled={busy || !!action} onClick={() => open(row, 'rename')}><Pencil size={15} />Đổi tên</button>
        <button disabled={busy || !!action} onClick={() => open(row, 'delete')}><Trash2 size={15} />Xóa</button>
      </div></details>
    </li>)}</ul>
    {notice && <div role="status" className="conversation-toast">{notice}<button aria-label="Đóng thông báo" onClick={() => setNotice('')}>×</button></div>}
    {action && <dialog ref={dialog} className="conversation-dialog" aria-labelledby="conversation-dialog-title" onCancel={event => { event.preventDefault(); if (!mutation.isPending) setAction(null); }}>
      <form onSubmit={event => { event.preventDefault(); if (!mutation.isPending) mutation.mutate(); }}>
        <h2 id="conversation-dialog-title">{action.kind === 'delete' ? 'Xóa cuộc trò chuyện?' : 'Đổi tên cuộc trò chuyện'}</h2>
        {action.kind === 'delete' ? <p>Toàn bộ lịch sử của “{action.row.title}” sẽ bị xóa. Thao tác này không thể hoàn tác.</p> : <label>Tiêu đề<input autoFocus maxLength={200} value={title} onChange={event => setTitle(event.target.value)} /></label>}
        {mutation.isError && <p role="alert">Không thể lưu thay đổi. Dữ liệu vẫn được giữ nguyên; hãy thử lại.</p>}
        <div><button type="button" disabled={mutation.isPending} onClick={() => setAction(null)}>Hủy</button><button type="submit" disabled={mutation.isPending || (action.kind === 'rename' && !title.trim())}>{mutation.isPending ? 'Đang xử lý…' : 'Xác nhận'}</button></div>
      </form>
    </dialog>}
  </aside>;
}
