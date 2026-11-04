import { api } from '../lib/api';
import { MOCK_AUTH_ENABLED } from '../lib/authMode';
import type { KnowledgeDocument, UploadDocumentInput, DocType } from '../types/document';
import type { Product } from '../types/product';

export const MOCK_DOCUMENTS_ENABLED = import.meta.env.DEV &&
  (MOCK_AUTH_ENABLED || import.meta.env.VITE_MOCK_DOCUMENTS === 'true');
export const MOCK_DOCUMENT_PRODUCTS: Product[] = [{
  id: 'demo-product', modelCode: 'WM-DEMO', name: 'Máy giặt demo', category: 'washing_machine',
  manufacturer: 'Demo', description: null, createdAt: '', updatedAt: '',
}];
export const MOCK_DOCUMENTS: KnowledgeDocument[] = (['completed', 'processing', 'pending', 'failed'] as const).map((status, index) => ({
  id: 'demo-document-' + index, fileName: ['huong-dan-su-dung.pdf', 'bao-hanh.pdf', 'cau-hoi-thuong-gap.docx', 'huong-dan-loi.pdf'][index],
  docType: (index === 1 ? 'warranty_policy' : index === 2 ? 'faq' : 'manual') as DocType,
  productId: index === 1 ? null : 'demo-product', status,
  progress: [100, 35, 0, 60][index], errorMessage: status === 'failed' ? 'Không đọc được nội dung file mẫu.' : null,
  uploadedById: 'demo-admin', createdAt: '2026-11-04T02:00:00Z', updatedAt: '2026-11-04T02:00:00Z',
}));
const demoDocuments = MOCK_DOCUMENTS.map(document => ({ ...document }));
export interface DocumentFilters { productId?: string; docType?: DocType }
export type DocumentProcessingStatus = Pick<KnowledgeDocument, 'id' | 'status' | 'progress' | 'errorMessage'>;
export const documentsApi = {
  getAll: async (filters: DocumentFilters = {}, { signal }: { signal?: AbortSignal } = {}): Promise<{ data: KnowledgeDocument[]; total: number }> => {
    if (MOCK_DOCUMENTS_ENABLED) {
      const data = demoDocuments.filter(doc => (!filters.productId || doc.productId === filters.productId) && (!filters.docType || doc.docType === filters.docType));
      return { data: data.map(doc => ({ ...doc })), total: data.length };
    }
    return (await api.get('/documents', { params: filters, signal })).data;
  },
  getStatus: async (id: string, { signal }: { signal?: AbortSignal } = {}): Promise<DocumentProcessingStatus> => {
    if (MOCK_DOCUMENTS_ENABLED) {
      const doc = demoDocuments.find(item => item.id === id);
      if (!doc) throw new Error('Tài liệu không tồn tại.');
      if (doc.status === 'pending' || doc.status === 'processing') {
        doc.progress = Math.min(100, doc.progress + 20);
        doc.status = doc.progress === 100 ? 'completed' : 'processing';
      }
      return { id: doc.id, status: doc.status, progress: doc.progress, errorMessage: doc.errorMessage };
    }
    return (await api.get('/documents/' + encodeURIComponent(id) + '/status', { signal })).data;
  },
  upload: async ({ file, docType, productId }: UploadDocumentInput): Promise<KnowledgeDocument> => {
    if (MOCK_DOCUMENTS_ENABLED) {
      const now = new Date().toISOString();
      const document: KnowledgeDocument = {
        id: crypto.randomUUID(), fileName: file.name, docType, productId: productId || null,
        status: 'pending', progress: 0, errorMessage: null, uploadedById: 'demo-admin', createdAt: now, updatedAt: now,
      };
      demoDocuments.unshift(document);
      return { ...document };
    }
    const form = new FormData();
    form.append('file', file);
    form.append('docType', docType);
    if (productId) form.append('productId', productId);
    return (await api.post<KnowledgeDocument>('/documents/upload', form, { timeout: 120_000 })).data;
  },
};
