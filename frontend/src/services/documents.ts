import { api } from '../lib/api';
import type { KnowledgeDocument, UploadDocumentInput } from '../types/document';

export const documentsApi = {
  upload: async ({ file, docType, productId }: UploadDocumentInput): Promise<KnowledgeDocument> => {
    const form = new FormData();
    form.append('file', file);
    form.append('docType', docType);
    if (productId) form.append('productId', productId);
    // Let the browser set multipart Content-Type including its boundary.
    return (await api.post<KnowledgeDocument>('/documents/upload', form, { timeout: 120_000 })).data;
  },
};
