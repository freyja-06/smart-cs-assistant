import {
  Controller,
  Get,
  Headers,
  ServiceUnavailableException,
  UnauthorizedException,
} from '@nestjs/common';
import { ApiExcludeController } from '@nestjs/swagger';
import { ConfigService } from '@nestjs/config';
import { timingSafeEqual } from 'node:crypto';
import { DocumentCatalogRefreshService } from './document-catalog-refresh.service.js';
import type {
  CatalogRefreshStatus,
  DocumentCatalogSnapshot,
} from './document-catalog.types.js';

const validSecret = (value: unknown): value is string =>
  typeof value === 'string' && value.length > 0 && [...value].every((char) => {
    const code = char.codePointAt(0) ?? 0;
    return code >= 33 && code <= 126;
  });

const sameSecret = (actual: string, expected: string): boolean => {
  const actualBytes = Buffer.from(actual, 'utf8');
  const expectedBytes = Buffer.from(expected, 'utf8');
  return (
    actualBytes.length === expectedBytes.length &&
    timingSafeEqual(actualBytes, expectedBytes)
  );
};

@ApiExcludeController()
@Controller('internal/document-catalog')
export class DocumentCatalogInternalController {
  constructor(
    private readonly config: ConfigService,
    private readonly refreshService: DocumentCatalogRefreshService,
  ) {}

  @Get()
  getLastSuccessfulSnapshot(
    @Headers('authorization') authorization: string | undefined,
  ): DocumentCatalogSnapshot {
    this.authorize(authorization);
    const snapshot = this.refreshService.getLastSuccessfulSnapshot();
    if (!snapshot) {
      throw new ServiceUnavailableException('No successful document catalog snapshot');
    }
    return snapshot;
  }

  @Get('status')
  getRefreshStatus(
    @Headers('authorization') authorization: string | undefined,
  ): CatalogRefreshStatus {
    this.authorize(authorization);
    return this.refreshService.getRefreshStatus();
  }

  private authorize(authorization: string | undefined): void {
    const secret = this.config.get<string>('TICKET_DISPATCH_SECRET');
    const [, scheme, credential] = authorization?.match(/^([^\s]+)\s+(.+)$/) ?? [];
    if (
      scheme?.toLowerCase() !== 'bearer' ||
      !validSecret(secret) ||
      !credential ||
      !sameSecret(credential, secret)
    ) {
      throw new UnauthorizedException('Unauthorized document catalog read');
    }
  }
}
