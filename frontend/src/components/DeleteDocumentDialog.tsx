import { useEffect, useRef } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Trash2, LoaderCircle } from 'lucide-react';
import axios from 'axios';
import { documentsApi } from '../services/documents';
import { apiErrorMessage } from '../lib/apiError';
import type { KnowledgeDocument } from '../types/document';

export default function DeleteDocumentDialog({ document: doc, onClose, onSuccess }: {
  document: KnowledgeDocument; onClose: () => void; onSuccess: (notice: string) => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const lock = useRef(false);
  const client = useQueryClient();
  const mutation = useMutation({
    mutationFn: () => documentsApi.deleteDocument(doc.id),
    onSuccess: async () => {
      await client.cancelQueries({ queryKey: ['documents', 'status', doc.id] });
      client.setQueryData<{ data: KnowledgeDocument[]; total: number }>(['documents', 'list'], previous => previous ? {
        data: previous.data.filter(item => item.id !== doc.id),
        total: Math.max(0, previous.total - (previous.data.some(item => item.id === doc.id) ? 1 : 0)),
      } : previous);
      client.removeQueries({ queryKey: ['documents', 'status', doc.id] });
      void client.invalidateQueries({ queryKey: ['documents'] });
      onSuccess('Đã xóa tài liệu “' + doc.fileName + '”.');
    },
    onSettled: () => { lock.current = false; },
  });
  useEffect(() => {
    const element = dialog.current!;
    const previous = window.document.activeElement as HTMLElement | null;
    element.showModal();
    element.querySelector<HTMLButtonElement>('[data-cancel]')?.focus();
    return () => { element.close(); previous?.focus(); };
  }, []);
  const error = axios.isAxiosError(mutation.error) && mutation.error.response?.status === 404
    ? 'Không tìm thấy tài liệu hoặc API xóa chưa được triển khai. Hãy làm mới danh sách và kiểm tra với backend.'
    : apiErrorMessage(mutation.error, 'Không thể xóa tài liệu. Vui lòng thử lại.');
  return <dialog ref={dialog} className="document-delete-dialog" aria-labelledby="document-delete-title" aria-describedby="document-delete-warning"
    onCancel={event => { event.preventDefault(); if (!lock.current) onClose(); }}>
    <h2 id="document-delete-title">Xóa tài liệu</h2>
    <p className="document-delete-name">{doc.fileName}</p>
    <p id="document-delete-warning">Bạn có chắc chắn muốn xóa tài liệu này? Toàn bộ dữ liệu trích xuất (chunks) liên quan cũng sẽ bị xóa khỏi hệ thống AI.</p>
    <p>Thao tác này không thể hoàn tác.</p>
    {mutation.isError && <p role="alert" className="document-error">{error}</p>}
    <div className="document-delete-actions" aria-busy={mutation.isPending}>
      <button data-cancel type="button" disabled={mutation.isPending} onClick={onClose}>Hủy</button>
      <button type="button" className="document-delete-confirm" disabled={mutation.isPending} onClick={() => {
        if (lock.current) return;
        lock.current = true;
        mutation.mutate();
      }}>{mutation.isPending ? <LoaderCircle size={18} className="document-spinner" /> : <Trash2 size={18} />}{mutation.isPending ? 'Đang xóa…' : 'Xác nhận xóa'}</button>
    </div>
  </dialog>;
}
