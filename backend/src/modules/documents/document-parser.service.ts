import { Injectable } from '@nestjs/common';
import * as fs from 'node:fs/promises';
import * as path from 'node:path';
import mammoth from 'mammoth';
import { PDFParse } from 'pdf-parse';

export interface ParsedPage {
  pageNumber: number;
  text: string;
}

export class DocumentParseError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'DocumentParseError';
  }
}

/**
 * Minimum number of non-whitespace characters on at least one page
 * for a PDF to be considered text-selectable rather than a scanned image.
 */
export const MIN_CHARS_PER_PAGE = 20;

export function cleanText(raw: string): string {
  if (!raw) return '';

  // 1. Remove \u0000 (cause of Postgres invalid byte sequence for encoding "UTF8")
  let text = raw.replaceAll('\u0000', '');

  // 2. Normalise line endings \r\n / \r -> \n
  text = text.replace(/\r\n|\r/g, '\n');

  // 3. For each line, collapse runs of spaces/tabs (incl. non-breaking space) to one space; trim each line
  text = text
    .split('\n')
    .map((line) => line.replace(/[^\S\n]+/g, ' ').trim())
    .join('\n');

  // 4. Collapse 3+ consecutive newlines to exactly 2 (keep paragraph breaks)
  text = text.replace(/\n{3,}/g, '\n\n');

  // 5. Trim the whole string
  return text.trim();
}

@Injectable()
export class DocumentParserService {
  async parse(filePath: string): Promise<ParsedPage[]> {
    const ext = path.extname(filePath).toLowerCase();

    if (ext === '.pdf') {
      return this.parsePdf(filePath);
    }

    if (ext === '.docx') {
      return this.parseDocx(filePath);
    }

    throw new DocumentParseError(`Unsupported file type: ${ext}`);
  }

  private async parsePdf(filePath: string): Promise<ParsedPage[]> {
    const data = await fs.readFile(filePath);
    const parser = new PDFParse({ data });

    let result;
    try {
      result = await parser.getText();
    } finally {
      await parser.destroy();
    }

    const pages = result.pages ?? [];
    const pageCount = pages.length;

    const cleanedList = pages.map((page) => ({
      num: page.num,
      text: cleanText(page.text || ''),
    }));

    const hasTextPage = cleanedList.some(
      (p) => p.text.replace(/\s/g, '').length >= MIN_CHARS_PER_PAGE,
    );

    if (pageCount === 0 || !hasTextPage) {
      throw new DocumentParseError(
        'PDF appears to be a scanned image without selectable text',
      );
    }

    return cleanedList
      .filter((p) => p.text.length > 0)
      .map((p) => ({
        pageNumber: p.num,
        text: p.text,
      }));
  }

  private async parseDocx(filePath: string): Promise<ParsedPage[]> {
    const result = await mammoth.extractRawText({ path: filePath });
    const cleaned = cleanText(result.value || '');

    if (cleaned.length === 0) {
      throw new DocumentParseError('Document contains no text');
    }

    return [
      {
        pageNumber: 1,
        text: cleaned,
      },
    ];
  }
}
