import { describe, it, expect, vi } from 'vitest';
import { Reflector } from '@nestjs/core';
import { BadRequestException } from '@nestjs/common';
import { DocumentsController } from './documents.controller.js';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { RolesGuard } from '../auth/roles.guard.js';
import { ROLES_KEY } from '../auth/roles.decorator.js';
import { UserRole } from '../../entities/enums.js';
import { documentFileFilter } from './documents.multer.js';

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
