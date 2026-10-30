import { describe, it, expect } from 'vitest';
import { QueryFailedError } from 'typeorm';
import { uniqueViolationColumn, isForeignKeyViolation } from './db-errors.js';

describe('db-errors helpers', () => {
  describe('uniqueViolationColumn', () => {
    it('returns the column parsed from detail on 23505 QueryFailedError', () => {
      const error = Object.assign(
        new QueryFailedError('INSERT INTO users ...', [], new Error()),
        {
          driverError: {
            code: '23505',
            detail: 'Key (email)=(test@example.com) already exists.',
          },
        },
      );
      expect(uniqueViolationColumn(error)).toBe('email');
    });

    it('returns model_code parsed from detail on 23505 QueryFailedError', () => {
      const error = Object.assign(
        new QueryFailedError('INSERT INTO products ...', [], new Error()),
        {
          driverError: {
            code: '23505',
            detail: 'Key (model_code)=(RT-AX57) already exists.',
          },
        },
      );
      expect(uniqueViolationColumn(error)).toBe('model_code');
    });

    it('returns undefined if code is not 23505', () => {
      const error = Object.assign(
        new QueryFailedError('DELETE FROM ...', [], new Error()),
        {
          driverError: {
            code: '23503',
            detail: 'Key (id)=(1) is still referenced from table tickets.',
          },
        },
      );
      expect(uniqueViolationColumn(error)).toBeUndefined();
    });

    it('returns undefined if detail format does not match', () => {
      const error = Object.assign(
        new QueryFailedError('INSERT ...', [], new Error()),
        {
          driverError: {
            code: '23505',
            detail: 'Some unexpected message',
          },
        },
      );
      expect(uniqueViolationColumn(error)).toBeUndefined();
    });

    it('returns undefined if error is not a QueryFailedError', () => {
      expect(
        uniqueViolationColumn(new Error('Standard error')),
      ).toBeUndefined();
      expect(uniqueViolationColumn(null)).toBeUndefined();
      expect(uniqueViolationColumn(undefined)).toBeUndefined();
      expect(uniqueViolationColumn('string error')).toBeUndefined();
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
