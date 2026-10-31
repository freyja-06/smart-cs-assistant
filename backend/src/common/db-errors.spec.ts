import { describe, it, expect } from 'vitest';
import { EntityMetadata, QueryFailedError } from 'typeorm';
import { uniqueViolationColumn, isForeignKeyViolation } from './db-errors.js';

describe('db-errors helpers', () => {
  const fakeMetadata = {
    uniques: [
      {
        name: 'UQ_users_email',
        columns: [{ propertyName: 'email' }],
      },
      {
        name: 'UQ_products_model_code',
        columns: [{ propertyName: 'modelCode' }],
      },
    ],
  } as unknown as EntityMetadata;

  describe('uniqueViolationColumn', () => {
    it('returns the property name when constraint matches metadata on 23505', () => {
      const error = Object.assign(
        new QueryFailedError('INSERT INTO users ...', [], new Error()),
        {
          driverError: {
            code: '23505',
            constraint: 'UQ_users_email',
          },
        },
      );
      expect(uniqueViolationColumn(error, fakeMetadata)).toBe('email');
    });

    it('returns modelCode when product model_code constraint matches metadata on 23505', () => {
      const error = Object.assign(
        new QueryFailedError('INSERT INTO products ...', [], new Error()),
        {
          driverError: {
            code: '23505',
            constraint: 'UQ_products_model_code',
          },
        },
      );
      expect(uniqueViolationColumn(error, fakeMetadata)).toBe('modelCode');
    });

    it('returns undefined if constraint is unknown', () => {
      const error = Object.assign(
        new QueryFailedError('INSERT INTO users ...', [], new Error()),
        {
          driverError: {
            code: '23505',
            constraint: 'UQ_unknown_constraint',
          },
        },
      );
      expect(uniqueViolationColumn(error, fakeMetadata)).toBeUndefined();
    });

    it('returns undefined if code is not 23505', () => {
      const error = Object.assign(
        new QueryFailedError('DELETE FROM ...', [], new Error()),
        {
          driverError: {
            code: '23503',
            constraint: 'UQ_users_email',
          },
        },
      );
      expect(uniqueViolationColumn(error, fakeMetadata)).toBeUndefined();
    });

    it('returns undefined if error has only detail and no constraint (no text parsing)', () => {
      const error = Object.assign(
        new QueryFailedError('INSERT ...', [], new Error()),
        {
          driverError: {
            code: '23505',
            detail: 'Key (email)=(test@example.com) already exists.',
          },
        },
      );
      expect(uniqueViolationColumn(error, fakeMetadata)).toBeUndefined();
    });

    it('returns undefined if error is not a QueryFailedError', () => {
      expect(
        uniqueViolationColumn(new Error('Standard error'), fakeMetadata),
      ).toBeUndefined();
      expect(uniqueViolationColumn(null, fakeMetadata)).toBeUndefined();
      expect(uniqueViolationColumn(undefined, fakeMetadata)).toBeUndefined();
      expect(
        uniqueViolationColumn('string error', fakeMetadata),
      ).toBeUndefined();
    });
  });

  describe('isForeignKeyViolation', () => {
    it('returns true on 23503 QueryFailedError', () => {
      const error = Object.assign(
        new QueryFailedError('DELETE FROM products ...', [], new Error()),
        {
          driverError: {
            code: '23503',
          },
        },
      );
      expect(isForeignKeyViolation(error)).toBe(true);
    });

    it('returns false when code is not 23503', () => {
      const error = Object.assign(
        new QueryFailedError('INSERT ...', [], new Error()),
        {
          driverError: {
            code: '23505',
          },
        },
      );
      expect(isForeignKeyViolation(error)).toBe(false);
    });

    it('returns false if error is not a QueryFailedError', () => {
      expect(isForeignKeyViolation(new Error('error'))).toBe(false);
      expect(isForeignKeyViolation(null)).toBe(false);
      expect(isForeignKeyViolation(undefined)).toBe(false);
    });
  });
});
