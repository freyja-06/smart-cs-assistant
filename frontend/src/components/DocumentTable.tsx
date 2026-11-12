import { Trash2, X } from 'lucide-react';
import DeleteDocumentDialog from './DeleteDocumentDialog';
import { useState, useEffect } from 'react';
import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { documentsApi, MOCK_DOCUMENTS_ENABLED } from '../services/documents';
import { DOC_TYPES, type DocumentStatus, type KnowledgeDocument } from '../types/document';
import type { Product } from '../types/product';

const STATUS: Record<DocumentStatus, string> = { pending: 'Đang chờ', processing: 'Đang xử lý', completed: 'Hoàn tất', failed: 'Lỗi' };
const active = (status: DocumentStatus) => status === 'pending' || status === 'processing';

function ProgressSubscription({ id }: { id: string }) {
  const client = useQueryClient();
  useEffect(() => documentsApi.subscribeProgressStream(id, event => {
    void client.cancelQueries({ queryKey: ['documents', 'status', id] });
    client.setQueryData(['documents', 'status', id], {
      id, status: event.status, progress: event.progress, errorMessage: event.errorMessage ?? null,
    });
  }, undefined, false), [id, client]);
  return null;
}
export default function DocumentTable({ products }: { products: Product[] }) {
  const client = useQueryClient();
  const [deleting, setDeleting] = useState<KnowledgeDocument | null>(null);
  const [notice, setNotice] = useState('');
  const [product, setProduct] = useState('');
  const [type, setType] = useState('');
  const [status, setStatus] = useState('');
  const [search, setSearch] = useState('');
  const list = useQuery({ queryKey: ['documents', 'list'], queryFn: ({ signal }) => documentsApi.getAll({}, { signal }) });
  const rows = list.data?.data ?? [];
  // Keep polling all active rows, including rows hidden by filters.
  const statuses = useQueries({ queries: rows.map(doc => ({
    queryKey: ['documents', 'status', doc.id],
    queryFn: async ({ signal }: { signal: AbortSignal }) => {
      const response = await documentsApi.getStatus(doc.id, { signal });
      const latest = client.getQueryData<{ id: string; status: DocumentStatus; progress: number; errorMessage: string | null }>(['documents', 'status', doc.id]);
      return latest && !active(latest.status) ? latest : response;
    },
    enabled: (query: { state: { data?: { status: DocumentStatus } } }) => active(doc.status) && active(query.state.data?.status ?? doc.status),
    refetchInterval: (query: { state: { data?: { status: DocumentStatus } } }) =>
      active(query.state.data?.status ?? doc.status) ? 2500 : false,
    retry: 1,
  })) });
  const merged = rows.map((doc, index) => ({ ...doc, ...(active(doc.status) ? statuses[index].data : undefined) }));
  const filtered = merged.filter(doc =>
    (!product || (product === 'general' ? !doc.productId : doc.productId === product)) &&
    (!type || doc.docType === type) && (!status || doc.status === status) &&
    doc.fileName.toLocaleLowerCase('vi').includes(search.trim().toLocaleLowerCase('vi')));
  return <section className="document-library" aria-labelledby="document-list-title">
    {merged.filter(doc => active(doc.status)).map(doc => <ProgressSubscription key={doc.id} id={doc.id} />)}
    {notice && <div className="document-toast" role="status"><span>{notice}</span><button type="button" aria-label="Đóng thông báo" onClick={() => setNotice('')}><X size={18} /></button></div>}
    {deleting && <DeleteDocumentDialog document={deleting} onClose={() => setDeleting(null)} onSuccess={message => { setDeleting(null); setNotice(message); }} />}
    <header><div><h2 id="document-list-title">Danh sách tài liệu</h2><p>{filtered.length} / {list.data?.total ?? 0} tài liệu{MOCK_DOCUMENTS_ENABLED ? ' · Dữ liệu demo' : ''}</p></div>
      <button type="button" disabled={list.isFetching} onClick={() => void list.refetch()}>Làm mới</button></header>
    <div className="document-filters">
      <label>Tìm tên file<input type="search" value={search} placeholder="Nhập tên tài liệu…" onChange={event => setSearch(event.target.value)} /></label>
      <label>Lọc sản phẩm<select value={product} onChange={event => setProduct(event.target.value)}><option value="">Tất cả sản phẩm</option><option value="general">Tài liệu chung</option>{products.map(item => <option key={item.id} value={item.id}>{item.modelCode}</option>)}</select></label>
      <label>Lọc loại tài liệu<select value={type} onChange={event => setType(event.target.value)}><option value="">Tất cả loại</option>{Object.entries(DOC_TYPES).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
      <label>Lọc trạng thái<select value={status} onChange={event => setStatus(event.target.value)}><option value="">Tất cả trạng thái</option>{Object.entries(STATUS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>
    </div>
    {list.isPending && <p role="status">Đang tải danh sách tài liệu…</p>}
    {list.isError && <p role="alert" className="document-error">Không tải được danh sách tài liệu. Bấm Làm mới để thử lại.</p>}
    {statuses.some(query => query.isError) && <p role="status" className="document-error">Chưa cập nhật được một số tiến độ. Hệ thống sẽ thử lại tự động.</p>}
    {!list.isPending && !list.isError && <div className="document-table-scroll"><table>
      <caption className="sr-only">Tài liệu tri thức và tiến độ xử lý</caption>
      <thead><tr>{['Tên file', 'Model thiết bị', 'Loại tài liệu', 'Thời gian tải lên', 'Trạng thái', 'Tiến độ', 'Thao tác'].map(label => <th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{filtered.map(doc => {
        const model = products.find(item => item.id === doc.productId);
        const date = new Date(doc.createdAt);
        const progress = doc.status === 'completed' ? 100 : Math.max(0, Math.min(100, Number.isFinite(doc.progress) ? doc.progress : 0));
        return <tr key={doc.id}>
          <td className="document-name"><strong>{doc.fileName}</strong>{doc.status === 'failed' && <small className="document-error">{doc.errorMessage || 'Xử lý thất bại. Vui lòng kiểm tra tài liệu.'}</small>}</td>
          <td>{!doc.productId ? 'Tài liệu chung' : model?.modelCode ?? 'Model không khả dụng'}</td>
          <td>{doc.docType === 'manual' ? 'HDSD' : doc.docType === 'warranty_policy' ? 'Bảo hành' : DOC_TYPES[doc.docType]}</td>
          <td>{Number.isNaN(date.getTime()) ? '—' : <time dateTime={doc.createdAt}>{date.toLocaleString('vi-VN')}</time>}</td>
          <td><span className={'document-badge status-' + doc.status}>{STATUS[doc.status]}</span></td>
                    <td><div className={'document-progress status-' + doc.status}><progress max={100} value={progress} aria-label={'Tiến độ ' + doc.fileName} /><span>{progress}%</span></div></td>
          <td><button type="button" className="document-delete-button" aria-label={'Xóa tài liệu ' + doc.fileName} onClick={() => { setNotice(''); setDeleting(doc); }}><Trash2 size={17} /><span>Xóa tài liệu</span></button></td>
        </tr>;
      })}{!filtered.length && <tr><td colSpan={7} className="document-empty">{rows.length ? 'Không có tài liệu phù hợp với bộ lọc.' : 'Chưa có tài liệu. Hãy tải tài liệu đầu tiên ở trên.'}</td></tr>}</tbody>
    </table></div>}
  </section>;
}
