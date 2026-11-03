import { Injectable } from '@nestjs/common';
import { DocType, ProductCategory } from '../../entities/enums.js';
import { ParsedPage } from './document-parser.service.js';

export const MAX_CHUNK_CHARS = 1200;
export const CHUNK_OVERLAP = 150;
export const DEFAULT_SECTION_TITLE = 'General';

export const SECTION_KEYWORDS: readonly string[] = [
  // Specifications
  'thông số kỹ thuật',
  'specifications',
  // Installation
  'hướng dẫn lắp đặt',
  'lắp đặt',
  'installation',
  // Usage / Operation
  'hướng dẫn sử dụng',
  'vận hành',
  'operation',
  'usage',
  'how to use',
  // Troubleshooting / Error codes
  'bảng mã lỗi',
  'mã lỗi',
  'khắc phục sự cố',
  'error codes',
  'troubleshooting',
  // Safety
  'cảnh báo an toàn',
  'an toàn',
  'safety warnings',
  'safety',
  // Warranty
  'điều khoản bảo hành',
  'bảo hành',
  'warranty policy',
  'warranty',
  // Maintenance / Cleaning
  'bảo trì',
  'vệ sinh',
  'maintenance',
  'cleaning',
  // Introduction / Overview
  'giới thiệu',
  'introduction',
  'overview',
  // Accessories
  'phụ kiện',
  'accessories',
  // FAQ
  'câu hỏi thường gặp',
  'faq',
];

export const PREFIX_REGEX =
  /^(?:(?:Phần|Chương|Mục|Section|Chapter|Part)\s+[\dIVXLCDM\w]+(?:\s*[:.-])?|\d+(?:\.\d+)*(?:[.:)]\s*|\s+)|\b[IVXLCDM]+[.:)]\s*|[A-Za-z][.:)]\s*)\s*/i;

export interface ChunkContext {
  productModel: string | null;
  category: ProductCategory | null;
  docType: DocType;
  fileName: string;
}

export interface ChunkMetadata {
  product_model: string | null;
  category: string | null;
  doc_type: string;
  page_number: number;
  file_name: string;
  section_title: string;
}

export interface DocumentChunkInput {
  chunkIndex: number;
  content: string;
  metadata: ChunkMetadata;
}

interface PageSegment {
  pageNumber: number;
  sectionTitle: string;
  text: string;
}

@Injectable()
export class ChunkingService {
  chunk(pages: ParsedPage[], context: ChunkContext): DocumentChunkInput[] {
    if (!pages || pages.length === 0) {
      return [];
    }

    const segments = this.extractSegments(pages);
    const result: DocumentChunkInput[] = [];
    let chunkIndex = 0;

    for (const segment of segments) {
      const subChunks = this.splitSegment(segment.text);
      for (const content of subChunks) {
        result.push({
          chunkIndex: chunkIndex++,
          content,
          metadata: {
            product_model: context.productModel ?? null,
            category: context.category ? String(context.category) : null,
            doc_type: String(context.docType),
            page_number: segment.pageNumber,
            file_name: context.fileName,
            section_title: segment.sectionTitle,
          },
        });
      }
    }

    return result;
  }

  private extractSegments(pages: ParsedPage[]): PageSegment[] {
    const segments: PageSegment[] = [];
    let currentSectionTitle = DEFAULT_SECTION_TITLE;

    for (const page of pages) {
      if (!page.text) continue;
      const lines = page.text.split('\n');
      let currentSegmentLines: string[] = [];

      for (const rawLine of lines) {
        const line = rawLine.trim();
        const heading = this.detectHeading(line);

        if (heading.isHeading) {
          const currentText = currentSegmentLines.join('\n').trim();
          if (currentText.length > 0) {
            segments.push({
              pageNumber: page.pageNumber,
              sectionTitle: currentSectionTitle,
              text: currentText,
            });
          }
          currentSectionTitle = heading.title;
          currentSegmentLines = [rawLine];
        } else {
          currentSegmentLines.push(rawLine);
        }
      }

      const endText = currentSegmentLines.join('\n').trim();
      if (endText.length > 0) {
        segments.push({
          pageNumber: page.pageNumber,
          sectionTitle: currentSectionTitle,
          text: endText,
        });
      }
    }

    return segments;
  }

  private detectHeading(trimmed: string): { isHeading: boolean; title: string } {
    if (!trimmed) {
      return { isHeading: false, title: '' };
    }

    // Must not end with . , ;
    if (/[.,;]$/.test(trimmed)) {
      return { isHeading: false, title: '' };
    }

    // Check prefix
    const prefixMatch = trimmed.match(PREFIX_REGEX);
    const prefix = prefixMatch ? prefixMatch[0] : '';
    const afterPrefix = trimmed.slice(prefix.length).trim();

    // If there is a colon followed by text AFTER the prefix, it is not a heading (e.g. key-value)
    if (/:\s*\S/.test(afterPrefix)) {
      return { isHeading: false, title: '' };
    }

    let title = afterPrefix || trimmed;
    title = title.replace(/:\s*$/, '').trim();

    if (!title) {
      return { isHeading: false, title: '' };
    }

    // Check known keywords (length <= 80)
    if (trimmed.length <= 80) {
      const lowerTitle = title.toLowerCase();
      const hasKeyword = SECTION_KEYWORDS.some((kw) => lowerTitle.startsWith(kw.toLowerCase()));
      if (hasKeyword) {
        return { isHeading: true, title };
      }
    }

    // Check ALL CAPS (length <= 60, >= 2 letters, >= 70% uppercase)
    if (trimmed.length <= 60) {
      const letters = trimmed.match(/\p{L}/gu) || [];
      if (letters.length >= 2) {
        const upper = trimmed.match(/\p{Lu}/gu) || [];
        if (upper.length / letters.length >= 0.7) {
          return { isHeading: true, title };
        }
      }
    }

    return { isHeading: false, title: '' };
  }

  private splitSegment(text: string): string[] {
    const trimmed = text.trim();
    if (trimmed.length <= MAX_CHUNK_CHARS) {
      return trimmed.length > 0 ? [trimmed] : [];
    }

    const chunks: string[] = [];
    let start = 0;

    while (start < trimmed.length) {
      if (trimmed.length - start <= MAX_CHUNK_CHARS) {
        const remaining = trimmed.slice(start).trim();
        if (remaining.length > 0) {
          chunks.push(remaining);
        }
        break;
      }

      const maxEnd = start + MAX_CHUNK_CHARS;
      const windowStart = Math.max(start + 1, maxEnd - 300);
      const windowText = trimmed.slice(windowStart, maxEnd);

      let cutOffset = -1;

      // 1. paragraph \n\n
      const pIdx = windowText.lastIndexOf('\n\n');
      if (pIdx !== -1) {
        cutOffset = windowStart + pIdx;
      } else {
        // 2. line \n
        const lIdx = windowText.lastIndexOf('\n');
        if (lIdx !== -1) {
          cutOffset = windowStart + lIdx;
        } else {
          // 3. sentence end (. ! ?)
          const sMatches = [...windowText.matchAll(/[.!?](?=\s|$)/g)];
          if (sMatches.length > 0) {
            const lastMatch = sMatches[sMatches.length - 1];
            cutOffset = windowStart + lastMatch.index + 1;
          } else {
            // 4. space
            const spIdx = windowText.lastIndexOf(' ');
            if (spIdx !== -1) {
              cutOffset = windowStart + spIdx;
            }
          }
        }
      }

      // If no boundary in the window, search across the entire chunk before hard cut
      if (cutOffset === -1) {
        const spIdx = trimmed.slice(start, maxEnd).lastIndexOf(' ');
        if (spIdx > 0) {
          cutOffset = start + spIdx;
        }
      }

      // A boundary is only usable if it is far enough from start (> start + CHUNK_OVERLAP)
      // to ensure the next chunk advances meaningfully. Otherwise hard-cut at start + MAX_CHUNK_CHARS.
      if (cutOffset === -1 || cutOffset <= start + CHUNK_OVERLAP) {
        cutOffset = maxEnd;
      }

      const chunkContent = trimmed.slice(start, cutOffset).trim();
      if (chunkContent.length > 0) {
        chunks.push(chunkContent);
      }

      // Overlap: next starts ~CHUNK_OVERLAP chars before cutOffset
      let targetStart = cutOffset - CHUNK_OVERLAP;
      if (targetStart <= start) {
        targetStart = start + 1;
      }

      const boundaryScanLimit = Math.min(cutOffset, targetStart + 50);
      let s = targetStart;
      while (s < boundaryScanLimit && !/\s/.test(trimmed[s])) {
        s++;
      }
      if (s < boundaryScanLimit) {
        while (s < cutOffset && /\s/.test(trimmed[s])) {
          s++;
        }
        targetStart = s;
      }

      start = Math.max(start + 1, targetStart);
    }

    return chunks;
  }
}
