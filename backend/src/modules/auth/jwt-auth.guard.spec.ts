import { describe, it, expect, beforeEach, vi } from 'vitest';
import { ExecutionContext, UnauthorizedException } from '@nestjs/common';
import { JwtService } from '@nestjs/jwt';
import { JwtAuthGuard } from './jwt-auth.guard.js';
import { UserRole } from '../../entities/enums.js';

describe('JwtAuthGuard', () => {
  let guard: JwtAuthGuard;
  let jwtService: JwtService;

  beforeEach(() => {
    jwtService = new JwtService({ secret: 'test-secret' });
    guard = new JwtAuthGuard(jwtService);
  });

  const createMockContext = (
    headers: Record<string, string>,
  ): { context: ExecutionContext; request: any } => {
    const request: any = { headers };
    const context = {
      switchToHttp: vi.fn().mockReturnValue({
        getRequest: vi.fn().mockReturnValue(request),
      }),
    } as unknown as ExecutionContext;
    return { context, request };
  };

  it('should throw UnauthorizedException if authorization header is missing', async () => {
    const { context } = createMockContext({});
    await expect(guard.canActivate(context)).rejects.toThrow(
      UnauthorizedException,
    );
  });

  it('should throw UnauthorizedException if header is not Bearer', async () => {
    const { context } = createMockContext({ authorization: 'Basic 12345' });
    await expect(guard.canActivate(context)).rejects.toThrow(
      UnauthorizedException,
    );
  });

  it('should throw UnauthorizedException if token is invalid or expired', async () => {
    const { context } = createMockContext({
      authorization: 'Bearer invalid.token.value',
    });
    await expect(guard.canActivate(context)).rejects.toThrow(
      UnauthorizedException,
    );
  });

  it('should set request.user and return true if token is valid', async () => {
    const token = await jwtService.signAsync({
      sub: 'user-uuid',
      email: 'user@example.com',
      role: UserRole.USER,
    });

    const { context, request } = createMockContext({
      authorization: `Bearer ${token}`,
    });
    const result = await guard.canActivate(context);

    expect(result).toBe(true);
    expect(request.user).toEqual({
      id: 'user-uuid',
      email: 'user@example.com',
      role: UserRole.USER,
    });
  });
});
