import {
  Injectable,
  ServiceUnavailableException,
  UnauthorizedException,
} from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import { timingSafeEqual } from 'node:crypto';

const CALLBACK_PATH = '/api/v1/internal/tickets/execute';
const TIMEOUT_MS = 7000;

function validSecret(value: unknown): value is string {
  return typeof value === 'string' && value.length > 0 && [...value].every((char) => {
    const code = char.codePointAt(0) ?? 0;
    return code >= 33 && code <= 126;
  });
}

function sameSecret(actual: string, expected: string): boolean {
  const actualBytes = Buffer.from(actual, 'utf8');
  const expectedBytes = Buffer.from(expected, 'utf8');
  return actualBytes.length === expectedBytes.length && timingSafeEqual(actualBytes, expectedBytes);
}

@Injectable()
export class TicketDispatch {
  constructor(private readonly config: ConfigService) {}

  private getSecret(name: string): string {
    const value = this.config.get<string>(name);
    if (!validSecret(value)) throw new ServiceUnavailableException('Ticket execution is unavailable');
    return value;
  }

  async dispatch(confirmationId: string): Promise<Record<string, unknown>> {
    const secret = this.getSecret('TICKET_DISPATCH_SECRET');
    const callback = this.getSecret('TICKET_CALLBACK_SECRET');
    if (sameSecret(secret, callback)) throw new ServiceUnavailableException('Ticket execution is unavailable');
    let url: URL;
    try {
      url = new URL(this.config.get<string>('AI_SERVICE_URL') ?? 'http://localhost:8000');
      if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || url.search || url.hash) {
        throw new Error('Invalid service URL');
      }
      url.pathname = url.pathname.replace(/\/+$/, '') + CALLBACK_PATH;
    } catch {
      throw new ServiceUnavailableException('Ticket execution is unavailable');
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT_MS);
    try {
      const response = await fetch(url.href, {
        method: 'POST',
        redirect: 'error',
        signal: controller.signal,
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${secret}`,
        },
        body: JSON.stringify({ confirmation_id: confirmationId }),
      });
      if (!response.ok) throw new ServiceUnavailableException('Ticket execution is unavailable');
      const payload = await response.json().catch(() => null);
      if (!payload || typeof payload !== 'object' || Array.isArray(payload)) {
        throw new ServiceUnavailableException('Ticket execution is unavailable');
      }
      return payload as Record<string, unknown>;
    } catch (error) {
      if (error instanceof ServiceUnavailableException) throw error;
      throw new ServiceUnavailableException('Ticket execution is unavailable');
    } finally {
      clearTimeout(timer);
    }
  }

  authorizeCallback(header: string | undefined): void {
    const expected = this.getSecret('TICKET_CALLBACK_SECRET');
    const [, scheme, credential] = header?.match(/^([^\s]+)\s+(.+)$/) ?? [];
    if (scheme?.toLowerCase() !== 'bearer' || !credential || !sameSecret(credential, expected)) {
      throw new UnauthorizedException('Unauthorized ticket callback');
    }
  }
}
