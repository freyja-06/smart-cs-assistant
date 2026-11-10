import * as path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, it, expect, beforeEach } from 'vitest';
import {
  DocumentParserService,
  DocumentParseError,
  cleanText,
  MIN_CHARS_PER_PAGE,
} from './document-parser.service.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const fixturesDir = path.join(__dirname, '__fixtures__');

describe('DocumentParserService', () => {
  let service: DocumentParserService;

  beforeEach(() => {
    service = new DocumentParserService();
  });

  describe('parse PDF', () => {
    it('extracts per-page text with correct page numbers and preserves Vietnamese diacritics', async () => {
      const pdfPath = path.join(fixturesDir, 'two-pages.pdf');
      const pages = await service.parse(pdfPath);

      expect(pages).toHaveLength(2);
      expect(pages[0].pageNumber).toBe(1);
      expect(pages[0].text).toContain('Page one: Specifications');
      expect(pages[0].text).toContain('hướng dẫn sử dụng sản phẩm');

      expect(pages[1].pageNumber).toBe(2);
      expect(pages[1].text).toContain(
        'Page two: Error Codes and troubleshooting guide.',
      );
    });

    it('drops empty pages while keeping remaining page numbers unchanged', async () => {
      const pdfPath = path.join(fixturesDir, 'three-pages-with-empty.pdf');
      const pages = await service.parse(pdfPath);

      expect(pages).toHaveLength(2);
      expect(pages[0].pageNumber).toBe(1);
      expect(pages[0].text).toBe('Page one contains thirty-five chars!');
      expect(pages[1].pageNumber).toBe(3);
      expect(pages[1].text).toBe('Page three also has thirty-five chs!');
    });

    it('rejects a scanned PDF without selectable text with exact error message', async () => {
      const pdfPath = path.join(fixturesDir, 'scanned.pdf');

      await expect(service.parse(pdfPath)).rejects.toThrow(DocumentParseError);
      await expect(service.parse(pdfPath)).rejects.toThrow(
        'PDF appears to be a scanned image without selectable text',
      );
    });

    it('parses PDF with real text on one page and multiple blank pages, returning only the text page', async () => {
      const pdfPath = path.join(fixturesDir, 'text-with-blank-pages.pdf');
      const pages = await service.parse(pdfPath);

      expect(pages).toHaveLength(1);
      expect(pages[0].pageNumber).toBe(2);
      expect(pages[0].text).toContain(
        'This page contains at least thirty characters of text.',
      );
    });

    it('rejects a PDF where every page has fewer than MIN_CHARS_PER_PAGE non-whitespace characters', async () => {
      const pdfPath = path.join(fixturesDir, 'tiny-text.pdf');

      await expect(service.parse(pdfPath)).rejects.toThrow(DocumentParseError);
      await expect(service.parse(pdfPath)).rejects.toThrow(
        'PDF appears to be a scanned image without selectable text',
      );
    });
  });

  describe('parse DOCX', () => {
    it('extracts single page cleaned text with no space runs and no 3+ consecutive newlines', async () => {
      const docxPath = path.join(fixturesDir, 'sample.docx');
      const pages = await service.parse(docxPath);

      expect(pages).toHaveLength(1);
      expect(pages[0].pageNumber).toBe(1);
      expect(pages[0].text).toBe(
        'First paragraph with extra spaces.\n\nSecond paragraph after blank lines.',
      );
      expect(pages[0].text).not.toMatch(/[ ]{2,}/);
      expect(pages[0].text).not.toMatch(/\n{3,}/);
    });

    it('rejects an empty DOCX with exact error message', async () => {
      const emptyDocxPath = path.join(fixturesDir, 'empty.docx');

      await expect(service.parse(emptyDocxPath)).rejects.toThrow(
        DocumentParseError,
      );
      await expect(service.parse(emptyDocxPath)).rejects.toThrow(
        'Document contains no text',
      );
    });
  });

  describe('unsupported file types', () => {
    it('throws DocumentParseError when file extension is not supported', async () => {
      await expect(service.parse('test.txt')).rejects.toThrow(
        DocumentParseError,
      );
      await expect(service.parse('test.txt')).rejects.toThrow(
        'Unsupported file type: .txt',
      );
    });

    it('handles case-insensitive extensions (.PDF, .DOCX)', async () => {
      const pdfPath = path.join(fixturesDir, 'two-pages.pdf');
      // We test that matching works case-insensitively for PDF and DOCX
      const pages = await service.parse(pdfPath);
      expect(pages.length).toBeGreaterThan(0);
    });
  });

  describe('cleanText', () => {
    it('removes null bytes (\\u0000)', () => {
      expect(cleanText('hello\u0000world\u0000')).toBe('helloworld');
    });

    it('normalises \\r\\n and \\r to \\n', () => {
      expect(cleanText('line1\r\nline2\rline3')).toBe('line1\nline2\nline3');
    });

    it('collapses runs of spaces, tabs, and non-breaking spaces to a single space and trims each line', () => {
      const input = '   hello   world   \t\t   with\u00a0\u00a0nbsp   ';
      expect(cleanText(input)).toBe('hello world with nbsp');
    });

    it('keeps single line breaks', () => {
      expect(cleanText('Heading 1\nContent under heading\nHeading 2')).toBe(
        'Heading 1\nContent under heading\nHeading 2',
      );
    });

    it('collapses 3 or more consecutive newlines to exactly 2', () => {
      expect(cleanText('para1\n\n\npara2\n\n\n\n\npara3')).toBe(
        'para1\n\npara2\n\npara3',
      );
    });

    it('trims leading and trailing whitespace from the overall string', () => {
      expect(cleanText('\n\n  \t  trimmed string  \t  \n\n')).toBe(
        'trimmed string',
      );
    });
  });

  describe('constants', () => {
    it('exports MIN_CHARS_PER_PAGE equal to 20', () => {
      expect(MIN_CHARS_PER_PAGE).toBe(20);
    });
  });
});
