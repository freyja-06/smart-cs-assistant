import { describe, it, expect } from 'vitest';
import { DEFAULT_CORS_ORIGINS, resolveCorsOrigins } from './cors.js';

describe('resolveCorsOrigins', () => {
  it('falls back to the default dev origins when nothing is configured', () => {
    expect(resolveCorsOrigins(undefined)).toEqual(DEFAULT_CORS_ORIGINS);
    expect(resolveCorsOrigins('')).toEqual(DEFAULT_CORS_ORIGINS);
    expect(resolveCorsOrigins('  ,  ')).toEqual(DEFAULT_CORS_ORIGINS);
  });

  it('allows the local dev servers on both 5173 and 5174', () => {
    expect(DEFAULT_CORS_ORIGINS).toEqual(
      expect.arrayContaining([
        'http://localhost:5173',
        'http://localhost:5174',
        'http://127.0.0.1:5173',
        'http://127.0.0.1:5174',
      ]),
    );
  });

  it('parses a comma-separated CORS_ORIGINS value, trimming blanks', () => {
    expect(resolveCorsOrigins(' http://a.test ,http://b.test, ,')).toEqual([
      'http://a.test',
      'http://b.test',
    ]);
  });
});
