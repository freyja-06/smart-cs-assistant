/**
 * Origins allowed to call the API during local development.
 *
 * Vite automatically increments the port when 5173 is already taken (for
 * example when the Docker frontend and a host `npm run dev` run side by side),
 * so both 5173 and 5174 must be allowed out of the box.
 */
export const DEFAULT_CORS_ORIGINS = [
  'http://localhost:5173',
  'http://127.0.0.1:5173',
  'http://localhost:5174',
  'http://127.0.0.1:5174',
  'http://localhost:3000',
  'http://127.0.0.1:3000',
];

/**
 * Resolves the CORS allow-list from a comma-separated `CORS_ORIGINS` value,
 * falling back to {@link DEFAULT_CORS_ORIGINS} when it is missing or blank.
 */
export function resolveCorsOrigins(raw = process.env.CORS_ORIGINS): string[] {
  const configured = (raw ?? '')
    .split(',')
    .map((origin) => origin.trim())
    .filter(Boolean);

  return configured.length > 0 ? configured : [...DEFAULT_CORS_ORIGINS];
}
