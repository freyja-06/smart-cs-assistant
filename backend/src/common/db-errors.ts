import { EntityMetadata, QueryFailedError } from 'typeorm';

interface PostgresDriverError {
  code?: string;
  detail?: string;
  constraint?: string;
}

/**
 * Identifies which entity property caused a Postgres unique violation (23505)
 * by matching the driver's structured `constraint` name against the entity's
 * TypeORM metadata (`metadata.uniques`).
 *
 * Using TypeORM's generated constraint name guarantees an exact match with the
 * database schema and avoids parsing localized error messages (`detail`).
 */
export function uniqueViolationColumn(
  error: unknown,
  metadata: EntityMetadata,
): string | undefined {
  if (!(error instanceof QueryFailedError)) {
    return undefined;
  }
  const driverError = error.driverError as PostgresDriverError | undefined;
  if (
    !driverError ||
    driverError.code !== '23505' ||
    typeof driverError.constraint !== 'string'
  ) {
    return undefined;
  }
  const unique = metadata?.uniques?.find(
    (u) => u.name === driverError.constraint,
  );
  return unique?.columns?.[0]?.propertyName;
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
