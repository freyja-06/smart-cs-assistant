import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { Reflector } from '@nestjs/core';
import { BadRequestException } from '@nestjs/common';
import { DocumentsController } from './documents.controller.js';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { RolesGuard } from '../auth/roles.guard.js';
import { ROLES_KEY } from '../auth/roles.decorator.js';
import { UserRole } from '../../entities/enums.js';
import {
  documentFileFilter,
  documentDestination,
  documentStorage,
} from './documents.multer.js';

describe('DocumentsController metadata', () => {
  const reflector = new Reflector();

  it('has JwtAuthGuard and RolesGuard at class level', () => {
    const guards = Reflect.getMetadata('__guards__', DocumentsController);
    expect(guards).toBeDefined();
    expect(guards).toContain(JwtAuthGuard);
    expect(guards).toContain(RolesGuard);
  });

  it('protects all routes with ADMIN role at class level', () => {
    const classRoles = reflector.get<UserRole[]>(
      ROLES_KEY,
      DocumentsController,
    );
    expect(classRoles).toEqual([UserRole.ADMIN]);
  });
});

describe('documentFileFilter', () => {
  it('accepts .pdf with application/pdf (case-insensitive extension)', () => {
    const cb = vi.fn();
    documentFileFilter(
      {},
      { originalname: 'manual.pdf', mimetype: 'application/pdf' },
      cb,
    );
    expect(cb).toHaveBeenCalledWith(null, true);

    const cbUpper = vi.fn();
    documentFileFilter(
      {},
      { originalname: 'MANUAL.PDF', mimetype: 'application/pdf' },
      cbUpper,
    );
    expect(cbUpper).toHaveBeenCalledWith(null, true);
  });

  it('accepts .docx with wordprocessingml MIME type (case-insensitive extension)', () => {
    const cb = vi.fn();
    documentFileFilter(
      {},
      {
        originalname: 'guide.docx',
        mimetype:
          'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      },
      cb,
    );
    expect(cb).toHaveBeenCalledWith(null, true);

    const cbUpper = vi.fn();
    documentFileFilter(
      {},
      {
        originalname: 'GUIDE.DOCX',
        mimetype:
          'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      },
      cbUpper,
    );
    expect(cbUpper).toHaveBeenCalledWith(null, true);
  });

  it('rejects .exe files', () => {
    const cb = vi.fn();
    documentFileFilter(
      {},
      {
        originalname: 'malware.exe',
        mimetype: 'application/x-msdownload',
      },
      cb,
    );
    expect(cb).toHaveBeenCalledWith(expect.any(BadRequestException), false);
    const err = cb.mock.calls[0][0];
    expect(err.message).toBe(
      'Only .pdf and .docx files with matching MIME types are allowed',
    );
  });

  it('rejects .pdf with wrong mimetype', () => {
    const cb = vi.fn();
    documentFileFilter(
      {},
      {
        originalname: 'fake.pdf',
        mimetype: 'image/png',
      },
      cb,
    );
    expect(cb).toHaveBeenCalledWith(expect.any(BadRequestException), false);
  });

  it('rejects legacy .doc files', () => {
    const cb = vi.fn();
    documentFileFilter(
      {},
      {
        originalname: 'legacy.doc',
        mimetype: 'application/msword',
      },
      cb,
    );
    expect(cb).toHaveBeenCalledWith(expect.any(BadRequestException), false);
  });

  it('rejects missing or empty file object', () => {
    const cb = vi.fn();
    documentFileFilter({}, undefined, cb);
    expect(cb).toHaveBeenCalledWith(expect.any(BadRequestException), false);
    const err = cb.mock.calls[0][0];
    expect(err.message).toBe('File is required');
  });
});

describe('documentStorage destination error handling', () => {
  const originalUploadDir = process.env.UPLOAD_DIR;
  let tempDirPath: string;

  beforeEach(() => {
    tempDirPath = fs.mkdtempSync(path.join(os.tmpdir(), 'doc-storage-test-'));
  });

  afterEach(() => {
    if (originalUploadDir === undefined) {
      delete process.env.UPLOAD_DIR;
    } else {
      process.env.UPLOAD_DIR = originalUploadDir;
    }
    fs.rmSync(tempDirPath, { recursive: true, force: true });
  });

  it('passes upload directory on success', () => {
    const targetDir = path.join(tempDirPath, 'valid-uploads');
    process.env.UPLOAD_DIR = targetDir;

    const cb = vi.fn();
    documentDestination({}, {}, cb);

    expect(cb).toHaveBeenCalledWith(null, targetDir);
    expect(fs.existsSync(targetDir)).toBe(true);
  });

  it('passes error to callback when upload dir cannot be created instead of throwing', () => {
    const filePath = path.join(tempDirPath, 'regular-file.txt');
    fs.writeFileSync(filePath, 'not a directory');
    // Creating a directory path under an existing regular file will cause ENOTDIR
    process.env.UPLOAD_DIR = path.join(filePath, 'impossible-dir');

    const cb = vi.fn();
    expect(() => {
      documentDestination({}, {}, cb);
    }).not.toThrow();

    expect(cb).toHaveBeenCalledWith(expect.any(Error), '');
  });

  it('handles destination error via documentStorage diskStorage instance', () => {
    const filePath = path.join(tempDirPath, 'regular-file.txt');
    fs.writeFileSync(filePath, 'not a directory');
    process.env.UPLOAD_DIR = path.join(filePath, 'impossible-dir');

    const storageWithDestination = documentStorage as unknown as {
      getDestination: (
        req: unknown,
        file: unknown,
        cb: (err: Error | null, destination: string) => void,
      ) => void;
    };

    const cb = vi.fn();
    expect(() => {
      storageWithDestination.getDestination({}, {}, cb);
    }).not.toThrow();

    expect(cb).toHaveBeenCalledWith(expect.any(Error), '');
  });
});
