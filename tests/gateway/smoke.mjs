// Run against Docker Compose local: node tests/gateway/smoke.mjs
import assert from 'node:assert/strict';
import { request } from 'node:http';

const upload = '/api/v1/documents/upload';
const boundary = 'gateway-smoke';
const prefix = Buffer.from(
  `--${boundary}\r\nContent-Disposition: form-data; name="docType"\r\n\r\nmanual\r\n` +
  `--${boundary}\r\nContent-Disposition: form-data; name="file"; filename="smoke.pdf"\r\n` +
  'Content-Type: application/pdf\r\n\r\n',
);
const suffix = Buffer.from(`\r\n--${boundary}--\r\n`);
const chunk = Buffer.alloc(1024 * 1024);

async function check(path, fileMiB, expectedStatus, method = 'POST') {
  const [status, contentType] = await new Promise((resolve, reject) => {
    const req = request(`http://127.0.0.1:8080${path}`, {
      method,
      headers: {
        'Content-Type': `multipart/form-data; boundary=${boundary}`,
        'Content-Length': prefix.length + fileMiB * chunk.length + suffix.length,
        Expect: '100-continue',
      },
    }, res => {
      res.resume();
      resolve([res.statusCode, res.headers['content-type']]);
    });
    req.on('error', reject);
    req.setTimeout(15_000, () => req.destroy(new Error(`Gateway timed out: ${path}`)));
    req.once('continue', () => {
      if (expectedStatus !== 401) {
        req.destroy(new Error(`${method} ${path} accepted a request that should be rejected early`));
        return;
      }
      // No JWT: prove the request reaches NestJS without creating a document.
      req.write(prefix);
      for (let i = 0; i < fileMiB; i++) req.write(chunk);
      req.end(suffix);
    });
    req.flushHeaders();
  });
  assert.equal(status, expectedStatus, `${method} ${path}, ${fileMiB} MiB: got ${status}`);
  if (expectedStatus === 401) assert.match(contentType ?? '', /^application\/json\b/);
  console.log(`${method} ${path}, ${fileMiB} MiB: ${status} as expected`);
}

await check(upload, 5, 401);
await check(upload, 50, 401);
await check(upload, 53, 413);
await check(upload, 5, 405, 'PUT');
await check('/api/v1/chat/stream', 5, 413);
