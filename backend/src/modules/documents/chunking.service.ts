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
  'cách sử dụng',
  'operation',
  'usage',
  'how to use',
  // Troubleshooting / Error codes
  'bảng mã lỗi',
  'mã lỗi',
  'khắc phục sự cố',
  'xử lý sự cố',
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
  'bảo quản',
  'maintenance',
  'cleaning',
  // Introduction / Overview
  'giới thiệu',
  'mô tả chung',
  'introduction',
  'overview',
  // Recycling
  'tái chế',
  // Accessories
  'phụ kiện',
  'accessories',
  // FAQ
  'câu hỏi thường gặp',
  'faq',
];

export const CALLOUT_STOP_LIST: readonly string[] = [
  'cảnh báo',
  'lưu ý',
  'thận trọng',
  'chú ý',
  'warning',
  'caution',
  'note',
  'notice',
];

const ERROR_CODE_STOP_WORDS = new Set<string>([
  'on', 'off', 'or', 'in', 'to', 'of', 'if', 'is', 'at', 'by', 'as', 'no',
  'up', 'it', 'be', 'do', 'go', 'so', 'we', 'he', 'me', 'my', 'an', 'and',
  'the', 'for', 'are', 'but', 'not', 'you', 'all', 'can', 'was', 'one',
  'our', 'out', 'end', 'yes', 'ok', 'em', 'max', 'min', 'led', 'lcd',
  'usb', 'lan', 'eco', 'app', 'faq',
]);

const LOWERCASE_ERROR_CODES = new Set<string>(['dr', 'vs']);

export const LANGUAGE_STOP_LIST: readonly string[] = [
  'tiếng việt',
  'english',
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

    const runningHeaders = this.detectRunningHeaders(pages);
    const segments = this.extractSegments(pages, runningHeaders);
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

  private detectRunningHeaders(pages: ParsedPage[]): Set<string> {
    if (!pages || pages.length < 3) {
      return new Set();
    }

    const minPages = Math.max(3, Math.ceil(pages.length * 0.3));
    const pageCounts = new Map<string, number>();

    for (const page of pages) {
      if (!page.text) continue;
      const lines = page.text.split('\n');
      const seenOnPage = new Set<string>();

      for (const rawLine of lines) {
        const norm = this.normalizeHeaderLine(rawLine, page.pageNumber);
        if (norm && !this.isCallout(norm)) {
          seenOnPage.add(norm);
        }
      }

      for (const norm of seenOnPage) {
        pageCounts.set(norm, (pageCounts.get(norm) || 0) + 1);
      }
    }

    const runningHeaders = new Set<string>();
    for (const [norm, count] of pageCounts.entries()) {
      if (count >= minPages) {
        runningHeaders.add(norm);
      }
    }

    return runningHeaders;
  }

  private normalizeHeaderLine(raw: string, pageNumber: number): string {
    let s = raw.trim();
    if (!s) return '';

    // Strip leading number only when it equals pageNumber ± 1
    const leadMatch = s.match(/^(\d+)\s+/);
    if (leadMatch) {
      const num = parseInt(leadMatch[1], 10);
      if (Math.abs(num - pageNumber) <= 1) {
        s = s.slice(leadMatch[0].length).trim();
      }
    }

    // Strip trailing number only when it equals pageNumber ± 1
    const trailMatch = s.match(/\s+(\d+)$/);
    if (trailMatch) {
      const num = parseInt(trailMatch[1], 10);
      if (Math.abs(num - pageNumber) <= 1) {
        s = s.slice(0, trailMatch.index).trim();
      }
    }

    // Standalone number matching pageNumber ± 1 collapses to empty
    if (/^\d+$/.test(s)) {
      const num = parseInt(s, 10);
      if (Math.abs(num - pageNumber) <= 1) {
        s = '';
      }
    }

    return s.normalize('NFC');
  }

  private isCallout(text: string): boolean {
    const s = text.trim().replace(/:\s*$/, '').toLowerCase().normalize('NFC');
    return CALLOUT_STOP_LIST.includes(s);
  }

  private isLanguageLabel(text: string): boolean {
    const s = text.trim().replace(/:\s*$/, '').toLowerCase().normalize('NFC');
    return LANGUAGE_STOP_LIST.includes(s);
  }

  private isParenthesesInvalid(title: string): boolean {
    if (/^[()]/.test(title)) {
      return true;
    }
    let openCount = 0;
    for (const ch of title) {
      if (ch === '(') openCount++;
      else if (ch === ')') {
        openCount--;
        if (openCount < 0) return true;
      }
    }
    return openCount !== 0;
  }

  private isErrorTableHeading(title: string): boolean {
    const norm = title.trim().normalize('NFC');
    if (!norm || /\p{Ll}/u.test(norm)) {
      return false;
    }
    return /^(?:LỖI|TÍNH NĂNG|CHỨC NĂNG|CẢNH BÁO|RÒ RỈ|MẤT ĐIỆN|ERROR|FAULT|WARNING)(?:\s|$)/u.test(
      norm,
    );
  }

  private isSingleErrorCodeToken(token: string): boolean {
    if (!/^(?=[A-Za-z0-9]{2,4}$)(?=.*[A-Za-z])[A-Za-z0-9]+$/.test(token)) {
      return false;
    }
    const lower = token.toLowerCase();
    if (ERROR_CODE_STOP_WORDS.has(lower)) {
      return false;
    }
    if (/^[A-Z][a-z]{2,3}$/.test(token)) {
      return false;
    }
    return /[A-Z0-9]/.test(token) || LOWERCASE_ERROR_CODES.has(token);
  }

  private isStandaloneErrorCodeLine(trimmed: string): boolean {
    if (!trimmed) {
      return false;
    }
    const tokens = trimmed.split(/\s+/);
    if (tokens.length < 1 || tokens.length > 5) {
      return false;
    }
    return tokens.every((token) => this.isSingleErrorCodeToken(token));
  }

  private isTocLine(line: string): boolean {
    if (/(?:\.{3,}|…)/.test(line)) {
      return true;
    }
    if (/(?:[\s.]|\.{2,})\d+(?:\s*[-–—]\s*\d+)?$/.test(line)) {
      return true;
    }
    return false;
  }

  private extractSegments(
    pages: ParsedPage[],
    runningHeaders: ReadonlySet<string>,
  ): PageSegment[] {
    const segments: PageSegment[] = [];
    let currentSectionTitle = DEFAULT_SECTION_TITLE;

    for (const page of pages) {
      if (!page.text) continue;
      const lines = page.text.split('\n');
      let currentSegmentLines: string[] = [];

      for (const rawLine of lines) {
        const line = rawLine.trim();
        if (!line) {
          currentSegmentLines.push(rawLine);
          continue;
        }

        // Rule 1: Running header/footer dropped from chunk content and never a heading
        const norm = this.normalizeHeaderLine(line, page.pageNumber);
        if (norm && runningHeaders.has(norm)) {
          continue;
        }

        const heading = this.detectHeading(line);

        if (heading.isHeading) {
          let carriedCodeLine: string | null = null;
          if (this.isErrorTableHeading(heading.title)) {
            let lastNonEmptyIdx = currentSegmentLines.length - 1;
            while (
              lastNonEmptyIdx >= 0 &&
              currentSegmentLines[lastNonEmptyIdx].trim().length === 0
            ) {
              lastNonEmptyIdx--;
            }
            if (
              lastNonEmptyIdx >= 0 &&
              this.isStandaloneErrorCodeLine(
                currentSegmentLines[lastNonEmptyIdx].trim(),
              )
            ) {
              carriedCodeLine = currentSegmentLines[lastNonEmptyIdx];
              currentSegmentLines = currentSegmentLines.slice(0, lastNonEmptyIdx);
            }
          }

          const currentText = currentSegmentLines.join('\n').trim();
          if (currentText.length > 0) {
            segments.push({
              pageNumber: page.pageNumber,
              sectionTitle: currentSectionTitle,
              text: currentText,
            });
          }
          currentSectionTitle = heading.title;
          currentSegmentLines = carriedCodeLine
            ? [carriedCodeLine, rawLine]
            : [rawLine];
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

    // Rule 4: Table-of-contents lines
    if (this.isTocLine(trimmed)) {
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

    // 2a: Unbalanced or leading parentheses
    if (this.isParenthesesInvalid(title)) {
      return { isHeading: false, title: '' };
    }

    // 2b: Single-letter tokens (average letters per word < 2)
    const words = title.split(/\s+/).filter(Boolean);
    const totalLetters = (title.match(/\p{L}/gu) || []).length;
    if (words.length > 0 && totalLetters / words.length < 2) {
      return { isHeading: false, title: '' };
    }

    const normTitle = title.normalize('NFC');
    const lowerTitle = normTitle.toLowerCase();

    // Callout stop-list (compare case-insensitively, stay inside section)
    if (this.isCallout(title)) {
      return { isHeading: false, title: '' };
    }

    // 2e: Language label stop-list
    if (this.isLanguageLabel(title)) {
      return { isHeading: false, title: '' };
    }

    // Rule 2: Keyword heading must start with an uppercase letter (Unicode-aware, length <= 80)
    if (trimmed.length <= 80 && /^\p{Lu}/u.test(normTitle)) {
      const hasKeyword = SECTION_KEYWORDS.some((kw) =>
        lowerTitle.startsWith(kw.toLowerCase().normalize('NFC')),
      );
      if (hasKeyword) {
        return { isHeading: true, title };
      }
    }

    // Rule 3 + 2c + 2d: ALL-CAPS headings:
    // length <= 60, no digits in trimmed or title
    if (trimmed.length <= 60 && !/\d/.test(trimmed) && !/\d/.test(title)) {
      // 2d: >= 2 words outside parentheses
      const outsideParen = title.replace(/\([^)]*\)/g, '').trim();
      const outsideWords = outsideParen.split(/\s+/).filter(Boolean);
      if (outsideWords.length >= 2) {
        // 2c: every word fully uppercase (no lowercase letters at all)
        if (!/\p{Ll}/u.test(title)) {
          // No repeated identical words
          const uniqueWords = new Set(words.map((w) => w.toLowerCase()));
          if (uniqueWords.size === words.length) {
            const letters = title.match(/\p{L}/gu) || [];
            if (letters.length >= 2) {
              return { isHeading: true, title };
            }
          }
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
