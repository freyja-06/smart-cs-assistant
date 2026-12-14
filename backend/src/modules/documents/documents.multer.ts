import {
  BadRequestException,
  CallHandler,
  ExecutionContext,
  Injectable,
  NestInterceptor,
} from '@nestjs/common';
import type { MulterOptions } from '@nestjs/platform-express/multer/interfaces/multer-options.interface.js';
import multer, { diskStorage } from 'multer';
import { extname } from 'node:path';
import { randomUUID } from 'node:crypto';
import * as fs from 'node:fs';
import { Observable } from 'rxjs';
import { catchError } from 'rxjs/operators';

const UTF8_FATAL_DECODER = new TextDecoder('utf-8', { fatal: true });

export function normalizeUploadedFileName(rawName: string): string {
  if (!rawName) return rawName;

  let hasHighByte = false;
  let allLatin1 = true;
  for (let index = 0; index < rawName.length; index += 1) {
    const code = rawName.charCodeAt(index);
    if (code > 0xff) {
      allLatin1 = false;
      break;
    }
    if (code >= 0x80) {
      hasHighByte = true;
    }
  }

  let normalized = rawName;
  if (allLatin1 && hasHighByte) {
    try {
      const decoded = UTF8_FATAL_DECODER.decode(Buffer.from(rawName, 'latin1'));
      if (decoded.length < rawName.length) {
        normalized = decoded;
      }
    } catch {
      // Genuine single-byte Latin-1 filename (e.g., "Café.pdf"): keep as-is.
    }
  }

  return normalized.normalize('NFC');
}

export const ALLOWED_DOC_EXTENSIONS = ['.pdf', '.docx'] as const;

export const ALLOWED_DOC_MIMES: Record<string, string> = {
  '.pdf': 'application/pdf',
  '.docx':
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
};

export function getUploadDir(): string {
  const dir = process.env.UPLOAD_DIR || './uploads';
  if (!fs.existsSync(dir)) {
    fs.mkdirSync(dir, { recursive: true });
  }
  return dir;
}

export function documentFileFilter(
  _req: unknown,
  file: { originalname?: string; mimetype?: string } | undefined,
  callback: (error: Error | null, acceptFile: boolean) => void,
): void {
  if (!file?.originalname) {
    callback(new BadRequestException('File is required'), false);
    return;
  }

  const ext = extname(file.originalname).toLowerCase();
  const expectedMime = ALLOWED_DOC_MIMES[ext];

  if (!expectedMime || file.mimetype !== expectedMime) {
    callback(
      new BadRequestException(
        'Only .pdf and .docx files with matching MIME types are allowed',
      ),
      false,
    );
    return;
  }

  callback(null, true);
}

export function documentDestination(
  _req: unknown,
  _file: unknown,
  cb: (error: Error | null, destination: string) => void,
): void {
  try {
    cb(null, getUploadDir());
  } catch (error) {
    cb(error as Error, '');
  }
}

export const documentStorage: multer.StorageEngine = diskStorage({
  destination: documentDestination,
  filename: (_req, file, cb) => {
    const ext = extname(file.originalname).toLowerCase();
    cb(null, `${randomUUID()}${ext}`);
  },
});

export const documentMulterOptions: MulterOptions = {
  storage: documentStorage,
  fileFilter: documentFileFilter,
  defParamCharset: 'utf8',
  limits: {
    fileSize: 50 * 1024 * 1024, // 50MB
  },
};

@Injectable()
export class FileCleanupInterceptor implements NestInterceptor {
  intercept(context: ExecutionContext, next: CallHandler): Observable<unknown> {
    return next.handle().pipe(
      catchError(async (err) => {
        const req = context.switchToHttp().getRequest();
        if (req?.file?.path) {
          try {
            await fs.promises.unlink(req.file.path);
          } catch {
            // ignore cleanup failure
          }
        }
        throw err;
      }),
    );
  }
}
