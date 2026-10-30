import { QueryFailedError } from 'typeorm';

interface PostgresDriverError {
  code?: string;
  detail?: string;
}

/**
 * Extracts the column name from a Postgres unique violation (23505) error's detail message.
 * e.g. "Key (email)=(foo@bar.com) already exists." -> "email"
 */
export function uniqueViolationColumn(error: unknown): string | undefined {
  if (!(error instanceof QueryFailedError)) {
    return undefined;
  }
  const driverError = error.driverError as PostgresDriverError | undefined;
  if (
    !driverError ||
    driverError.code !== '23505' ||
    typeof driverError.detail !== 'string'
  ) {
    return undefined;
  }
  const match = driverError.detail.match(/Key \((.+?)\)=/);
  return match ? match[1] : undefined;
}

/**
 * Returns true if the error is a Postgres foreign key violation (23503).
 */
export function isForeignKeyViolation(error: unknown): boolean {
  if (!(error instanceof QueryFailedError)) {
    return false;
  }
  const driverError = error.driverError as PostgresDriverError | undefined;
  return driverError?.code === '23503';
}
