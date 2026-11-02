import { describe, it, expect, beforeEach, vi } from 'vitest';
import { Test, TestingModule } from '@nestjs/testing';
import { getRepositoryToken } from '@nestjs/typeorm';
import { QueryFailedError } from 'typeorm';
import { JwtService } from '@nestjs/jwt';
import { ConflictException, UnauthorizedException } from '@nestjs/common';
import bcrypt from 'bcryptjs';
import { AuthService } from './auth.service.js';
import { User } from '../../entities/user.entity.js';
import { UserRole } from '../../entities/enums.js';

describe('AuthService', () => {
  let service: AuthService;
  let jwtService: JwtService;
  let mockRepository: {
    findOne: ReturnType<typeof vi.fn>;
    create: ReturnType<typeof vi.fn>;
    save: ReturnType<typeof vi.fn>;
    metadata: unknown;
  };

  const JWT_SECRET = 'test-jwt-secret-key-12345';

  beforeEach(async () => {
    mockRepository = {
      findOne: vi.fn(),
      create: vi.fn((dto) => ({ id: 'mock-uuid', ...dto })),
      save: vi.fn((entity) => Promise.resolve(entity)),
      metadata: {
        uniques: [
          {
            name: 'UQ_users_email',
            columns: [{ propertyName: 'email' }],
          },
        ],
      },
    };

    jwtService = new JwtService({
      secret: JWT_SECRET,
      signOptions: { expiresIn: '7d' },
    });

    const module: TestingModule = await Test.createTestingModule({
      providers: [
        AuthService,
        {
          provide: getRepositoryToken(User),
          useValue: mockRepository,
        },
        {
          provide: JwtService,
          useValue: jwtService,
        },
      ],
    }).compile();

    service = module.get<AuthService>(AuthService);
  });

  describe('register', () => {
    it('should hash the password and force role user', async () => {
      mockRepository.findOne.mockResolvedValue(null);

      const registerDto = {
        email: 'test.user@example.com',
        password: 'password123',
        fullName: 'Test User',
      };

      const result = await service.register(registerDto);

      expect(mockRepository.findOne).toHaveBeenCalledWith({
        where: { email: 'test.user@example.com' },
      });

      expect(mockRepository.create).toHaveBeenCalledWith(
        expect.objectContaining({
          email: 'test.user@example.com',
          fullName: 'Test User',
          role: UserRole.USER,
        }),
      );

      const createdUser = mockRepository.create.mock.calls[0][0];
      // Password must be hashed with bcrypt, not plain text
      expect(createdUser.passwordHash).not.toBe('password123');
      const isHashValid = await bcrypt.compare(
        'password123',
        createdUser.passwordHash,
      );
      expect(isHashValid).toBe(true);

      // Returned response shape
      expect(result).toHaveProperty('access_token');
      expect(result.user).toEqual({
        id: 'mock-uuid',
        email: 'test.user@example.com',
        fullName: 'Test User',
        role: UserRole.USER,
      });
      expect(result.user).not.toHaveProperty('passwordHash');

      // Verify token payload
      const decoded = await jwtService.verifyAsync(result.access_token);
      expect(decoded.sub).toBe('mock-uuid');
      expect(decoded.email).toBe('test.user@example.com');
      expect(decoded.role).toBe(UserRole.USER);
    });

    it('should throw ConflictException if email is already registered', async () => {
      mockRepository.findOne.mockResolvedValue({
        id: 'existing-id',
        email: 'existing@example.com',
      });

      await expect(
        service.register({
          email: 'existing@example.com',
          password: 'password123',
          fullName: 'Existing User',
        }),
      ).rejects.toThrow(ConflictException);

      expect(mockRepository.create).not.toHaveBeenCalled();
      expect(mockRepository.save).not.toHaveBeenCalled();
    });

    it('should throw ConflictException when a concurrent insert hits the unique index', async () => {
      mockRepository.findOne.mockResolvedValue(null);
      mockRepository.save.mockRejectedValue(
        Object.assign(new QueryFailedError('INSERT ...', [], new Error()), {
          driverError: {
            code: '23505',
            constraint: 'UQ_users_email',
          },
        }),
      );

      await expect(
        service.register({
          email: 'race@example.com',
          password: 'password123',
          fullName: 'Race User',
        }),
      ).rejects.toThrow(ConflictException);
    });

    it('should rethrow unrelated unique constraint violation on register', async () => {
      mockRepository.findOne.mockResolvedValue(null);
      const unrelatedUniqueError = Object.assign(
        new QueryFailedError('INSERT ...', [], new Error()),
        {
          driverError: {
            code: '23505',
            constraint: 'UQ_users_other',
          },
        },
      );
      mockRepository.save.mockRejectedValue(unrelatedUniqueError);

      await expect(
        service.register({
          email: 'race@example.com',
          password: 'password123',
          fullName: 'Race User',
        }),
      ).rejects.toThrow(unrelatedUniqueError);
    });

    it('should rethrow unrelated DB error on register', async () => {
      mockRepository.findOne.mockResolvedValue(null);
      const unrelatedError = new Error('Connection timeout');
      mockRepository.save.mockRejectedValue(unrelatedError);

      await expect(
        service.register({
          email: 'race@example.com',
          password: 'password123',
          fullName: 'Race User',
        }),
      ).rejects.toThrow(unrelatedError);
    });
  });

  describe('login', () => {
    it('should throw UnauthorizedException if user not found', async () => {
      mockRepository.findOne.mockResolvedValue(null);

      await expect(
        service.login({
          email: 'unknown@example.com',
          password: 'password123',
        }),
      ).rejects.toThrow(UnauthorizedException);
    });

    it('should throw UnauthorizedException if password mismatch', async () => {
      const hashedPassword = await bcrypt.hash('correctPassword', 10);
      mockRepository.findOne.mockResolvedValue({
        id: 'user-id',
        email: 'user@example.com',
        passwordHash: hashedPassword,
        fullName: 'User',
        role: UserRole.USER,
      });

      await expect(
        service.login({
          email: 'user@example.com',
          password: 'wrongPassword',
        }),
      ).rejects.toThrow(UnauthorizedException);
    });

    it('should succeed and return token + user without passwordHash on correct credentials', async () => {
      const hashedPassword = await bcrypt.hash('password123', 10);
      const user = {
        id: 'user-123',
        email: 'user@example.com',
        passwordHash: hashedPassword,
        fullName: 'Nguyen Van A',
        role: UserRole.USER,
      };
      mockRepository.findOne.mockResolvedValue(user);

      const result = await service.login({
        email: 'user@example.com',
        password: 'password123',
      });

      expect(result).toHaveProperty('access_token');
      expect(result.user).toEqual({
        id: 'user-123',
        email: 'user@example.com',
        fullName: 'Nguyen Van A',
        role: UserRole.USER,
      });
      expect((result.user as any).passwordHash).toBeUndefined();

      // Verify token
      const decoded = await jwtService.verifyAsync(result.access_token);
      expect(decoded.sub).toBe('user-123');
      expect(decoded.email).toBe('user@example.com');
      expect(decoded.role).toBe(UserRole.USER);
    });
  });
});
