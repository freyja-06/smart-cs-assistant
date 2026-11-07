export const DOC_TYPES = {
  manual: 'Hướng dẫn sử dụng',
  warranty_policy: 'Chính sách bảo hành',
  faq: 'Câu hỏi thường gặp',
  guide: 'Hướng dẫn thực hành',
  safety: 'Hướng dẫn an toàn',
  catalog: 'Danh mục sản phẩm',
  dimensions: 'Kích thước và thông số',
  other: 'Tài liệu khác',
} as const;
export type DocType = keyof typeof DOC_TYPES;
export type DocumentStatus = 'pending' | 'processing' | 'completed' | 'failed';

export interface IngestionProgressEvent {
  documentId: string;
  status: DocumentStatus;
  progress: number;
  stage?: string;
  processedChunks?: number;
  totalChunks?: number;
  errorMessage?: string | null;
}

// Names match the backend DocumentResponseDto.
export interface KnowledgeDocument {
  id: string;
  fileName: string;
  docType: DocType;
  productId: string | null;
  status: DocumentStatus;
  progress: number;
  errorMessage: string | null;
  uploadedById: string;
  createdAt: string;
  updatedAt: string;
}
export interface UploadDocumentInput {
  file: File;
  docType: DocType;
  productId?: string;
}
export const MAX_DOCUMENT_SIZE = 50 * 1024 * 1024;
