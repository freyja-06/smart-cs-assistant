import DocumentTable from '../../components/DocumentTable';
import { useState, type FormEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useDropzone } from 'react-dropzone';
import { FileText, UploadCloud, X, LoaderCircle } from 'lucide-react';
import { productsApi } from '../../services/products';
import { documentsApi, MOCK_DOCUMENTS_ENABLED, MOCK_DOCUMENT_PRODUCTS } from '../../services/documents';
import { apiErrorMessage } from '../../lib/apiError';
import { DOC_TYPES, MAX_DOCUMENT_SIZE, type DocType } from '../../types/document';
import './AdminDocuments.css';

export default function AdminDocuments() {
  const [file, setFile] = useState<File | null>(null);
  const [docType, setDocType] = useState<DocType>('manual');
  const [productId, setProductId] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const client = useQueryClient();
  const products = useQuery({ queryKey: MOCK_DOCUMENTS_ENABLED ? ['document-demo-products'] : ['products'], queryFn: ({ signal }) => MOCK_DOCUMENTS_ENABLED ? Promise.resolve({ data: MOCK_DOCUMENT_PRODUCTS, total: MOCK_DOCUMENT_PRODUCTS.length }) : productsApi.getAll({ signal }) });
  const upload = useMutation({
    mutationFn: documentsApi.upload,
    onSuccess: document => {
      setNotice('Đã tiếp nhận “' + document.fileName + '”. Máy chủ sẽ xử lý tài liệu; đây chưa phải thông báo xử lý hoàn tất.');
      setFile(null);
      void client.invalidateQueries({ queryKey: ['documents'] });
    },
  });
  const dropzone = useDropzone({
    accept: {
      'application/pdf': ['.pdf'],
      'application/vnd.openxmlformats-officedocument.wordprocessingml.document': ['.docx'],
    },
    multiple: false,
    maxSize: MAX_DOCUMENT_SIZE,
    minSize: 1,
    disabled: upload.isPending,
    validator: candidate => /\.(pdf|docx)$/i.test(candidate.name) ? null : { code: 'file-invalid-type', message: 'Chỉ nhận PDF hoặc DOCX.' },
    onDrop: (accepted, rejected) => {
      setNotice('');
      upload.reset();
      if (rejected.length) {
        setError('Chọn một file PDF hoặc DOCX, không rỗng và không quá 50 MB.');
        return;
      }
      setFile(accepted[0] ?? null);
      setError('');
    },
  });
  const isGeneral = docType === 'warranty_policy' && !productId;
  const validProduct = products.data?.data.some(product => product.id === productId);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (upload.isPending) return;
    setNotice('');
    if (!file) { setError('Vui lòng chọn tài liệu cần tải lên.'); return; }
    if (!isGeneral && !validProduct) { setError('Vui lòng chọn sản phẩm trong danh sách.'); return; }
    setError('');
    upload.mutate({ file, docType, ...(productId ? { productId } : {}) });
  }
  return <main className="dashboard">
    <div className="page-heading"><div><span className="section-kicker">QUẢN TRỊ TRI THỨC</span>
      <h1>Kho tài liệu</h1><p>Bổ sung tài liệu để trợ lý có thể hỗ trợ khách hàng chính xác hơn.</p>
    </div></div>
    <form className="document-upload" onSubmit={submit} noValidate aria-busy={upload.isPending}>
      <header><FileText size={26} /><div><h2>Upload tài liệu tri thức</h2><p>Chọn tài liệu và sản phẩm liên quan để bắt đầu.</p></div></header>
      <div {...dropzone.getRootProps({ className: 'document-dropzone' + (dropzone.isDragActive ? ' is-dragging' : ''), role: 'button', 'aria-label': 'Chọn hoặc kéo thả tài liệu', 'aria-disabled': upload.isPending, 'aria-describedby': 'document-file-hint' })}>
        <input {...dropzone.getInputProps({ 'aria-label': 'File tài liệu' })} />
        <UploadCloud size={36} aria-hidden="true" />
        <strong>{dropzone.isDragActive ? 'Thả tài liệu vào đây' : 'Kéo thả tài liệu vào đây'}</strong>
        <span>hoặc bấm để chọn file từ máy tính</span>
        <small id="document-file-hint">PDF hoặc DOCX · Tối đa 50 MB · Mỗi lần một tài liệu</small>
      </div>
      {file && <div className="document-file"><FileText aria-hidden="true" /><div><strong>{file.name}</strong><span>{file.size < 1024 * 1024 ? (file.size / 1024).toFixed(1) + ' KB' : (file.size / 1024 / 1024).toFixed(2) + ' MB'}</span></div>
        <button type="button" aria-label="Xóa file đã chọn" disabled={upload.isPending} onClick={() => { setFile(null); setError(''); upload.reset(); }}><X size={20} /></button></div>}
      <div className="document-fields">
        <label htmlFor="document-type">Loại tài liệu
          <select id="document-type" value={docType} disabled={upload.isPending} onChange={event => { setDocType(event.target.value as DocType); setError(''); upload.reset(); }}>
            {Object.entries(DOC_TYPES).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
        <label htmlFor="document-product">Sản phẩm (Product Model){docType !== 'warranty_policy' && ' *'}
          <select id="document-product" value={productId} disabled={upload.isPending || products.isPending} required={docType !== 'warranty_policy'} onChange={event => { setProductId(event.target.value); setError(''); upload.reset(); }}>
            {docType === 'warranty_policy' ? <option value="">Tài liệu chung / Không gắn model riêng</option> : <option value="" disabled>{products.isPending ? 'Đang tải sản phẩm…' : 'Chọn sản phẩm'}</option>}
            {products.data?.data.map(product => <option key={product.id} value={product.id}>{product.modelCode} — {product.name}</option>)}
          </select>
        </label>
      </div>
      {products.isError && <div className="document-error" role="alert">Không tải được danh sách sản phẩm. <button type="button" disabled={products.isFetching || upload.isPending} onClick={() => void products.refetch()}>Thử lại</button></div>}
      {products.isSuccess && !products.data.data.length && <p>Chưa có sản phẩm. Hãy thêm sản phẩm trước khi tải tài liệu gắn model.</p>}
      {error && <p className="document-error" role="alert">{error}</p>}
      {upload.isError && <p className="document-error" role="alert">{apiErrorMessage(upload.error, 'Không thể tải tài liệu. Vui lòng thử lại.')}</p>}
      {notice && <p className="document-success" role="status">{notice}</p>}
      <footer><span>Chỉ chính sách bảo hành được phép không gắn sản phẩm.</span>
        <button className="document-submit" type="submit" disabled={upload.isPending || (!isGeneral && (products.isPending || products.isError))}>
          {upload.isPending ? <LoaderCircle size={20} className="document-spinner" /> : <UploadCloud size={20} />}
          {upload.isPending ? 'Đang tải lên…' : 'Tải lên & Xử lý'}
        </button>
      </footer>
    </form>
    <DocumentTable products={products.data?.data ?? []} />
  </main>;
}
