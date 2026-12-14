import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { Reflector } from '@nestjs/core';
import {
  BadRequestException,
  ConflictException,
  NotFoundException,
} from '@nestjs/common';
import { plainToInstance } from 'class-transformer';
import { validate } from 'class-validator';
import { DocumentsController } from './documents.controller.js';
import { DocumentsService } from './documents.service.js';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { RolesGuard } from '../auth/roles.guard.js';
import { ROLES_KEY } from '../auth/roles.decorator.js';
import { DocumentStatus, UserRole } from '../../entities/enums.js';
import { QueryDocumentDto } from './dto/document-response.dto.js';
import {
  documentFileFilter,
  documentDestination,
  documentMulterOptions,
  documentStorage,
  normalizeUploadedFileName,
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

describe('UTF-8 uploaded filename support', () => {
  it('configures multer with utf8 defParamCharset', () => {
    expect(documentMulterOptions.defParamCharset).toBe('utf8');
  });

  it('recovers UTF-8 Vietnamese filename decoded as latin1 mojibake', () => {
    const expected =
      '5 - Panasonic Điều hoà - máy lạnh Một chiều Inverter dòng U Cao cấp.pdf';
    const mojibake = Buffer.from(expected, 'utf8').toString('latin1');
    expect(normalizeUploadedFileName(mojibake)).toBe(expected.normalize('NFC'));
  });

  it('preserves already-valid UTF-8 Vietnamese filenames and normalizes NFD to NFC', () => {
    const expected =
      '5 - Panasonic Điều hoà - máy lạnh Một chiều Inverter dòng U Cao cấp.pdf';
    expect(normalizeUploadedFileName(expected)).toBe(expected.normalize('NFC'));
    expect(normalizeUploadedFileName(expected.normalize('NFD'))).toBe(
      expected.normalize('NFC'),
    );
  });

  it('preserves pure ASCII and valid single-byte Latin-1 accented filenames', () => {
    expect(normalizeUploadedFileName('manual.pdf')).toBe('manual.pdf');
    expect(normalizeUploadedFileName('Café.pdf')).toBe('Café.pdf');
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

describe('DocumentsController DELETE /documents/:id route', () => {
  let controller: DocumentsController;
  let mockDocumentsService: {
    remove: ReturnType<typeof vi.fn>;
  };

  beforeEach(() => {
    mockDocumentsService = {
      remove: vi.fn(),
    };
    controller = new DocumentsController(
      mockDocumentsService as unknown as DocumentsService,
    );
  });

  it('delegates remove call to documentsService.remove and resolves with void', async () => {
    mockDocumentsService.remove.mockResolvedValue(undefined);

    await expect(
      controller.remove('b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22'),
    ).resolves.toBeUndefined();
    expect(mockDocumentsService.remove).toHaveBeenCalledWith(
      'b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22',
    );
  });

  it('propagates NotFoundException (404) when document not found', async () => {
    mockDocumentsService.remove.mockRejectedValue(
      new NotFoundException(
        'Document with ID b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22 not found',
      ),
    );

    await expect(
      controller.remove('b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22'),
    ).rejects.toThrow(NotFoundException);
  });

  it('propagates ConflictException (409) when document is still processing', async () => {
    mockDocumentsService.remove.mockRejectedValue(
      new ConflictException(
        'Document is still being processed. Try again when it has completed or failed.',
      ),
    );

    await expect(
      controller.remove('b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22'),
    ).rejects.toThrow(ConflictException);
  });
});

describe('QueryDocumentDto status validation', () => {
  it('validates valid DocumentStatus enum values', async () => {
    for (const status of Object.values(DocumentStatus)) {
      const dto = plainToInstance(QueryDocumentDto, { status });
      const errors = await validate(dto);
      expect(errors).toHaveLength(0);
      expect(dto.status).toBe(status);
    }
  });

  it('transforms empty string status to undefined and passes validation', async () => {
    const dto = plainToInstance(QueryDocumentDto, { status: '' });
    const errors = await validate(dto);
    expect(errors).toHaveLength(0);
    expect(dto.status).toBeUndefined();
  });

  it('rejects invalid status value', async () => {
    const dto = plainToInstance(QueryDocumentDto, {
      status: 'invalid_status_value',
    });
    const errors = await validate(dto);
    expect(errors).toHaveLength(1);
    expect(errors[0].property).toBe('status');
  });
});
