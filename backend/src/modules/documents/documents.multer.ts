import {
  BadRequestException,
  CallHandler,
  ExecutionContext,
  Injectable,
  NestInterceptor,
} from '@nestjs/common';
import multer, { diskStorage } from 'multer';
import { extname } from 'node:path';
import { randomUUID } from 'node:crypto';
import * as fs from 'node:fs';
import { Observable } from 'rxjs';
import { catchError } from 'rxjs/operators';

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
