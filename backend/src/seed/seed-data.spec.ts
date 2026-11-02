import { describe, it, expect } from 'vitest';
import { UserRole } from '../entities/enums.js';
import { buildSeedUsers, findRoleConflicts } from './seed-data.js';

describe('seed-data', () => {
  describe('buildSeedUsers', () => {
    it('throws when SEED_ADMIN_PASSWORD is missing/undefined', () => {
      expect(() => buildSeedUsers({})).toThrow(
        /SEED_ADMIN_PASSWORD environment variable is required/,
      );
    });

    it('throws when SEED_ADMIN_PASSWORD is empty or only whitespace', () => {
      expect(() => buildSeedUsers({ SEED_ADMIN_PASSWORD: '' })).toThrow(
        /SEED_ADMIN_PASSWORD environment variable is required/,
      );
      expect(() => buildSeedUsers({ SEED_ADMIN_PASSWORD: '   ' })).toThrow(
        /SEED_ADMIN_PASSWORD environment variable is required/,
      );
    });

    it('throws when SEED_ADMIN_PASSWORD is "change-me"', () => {
      expect(() =>
        buildSeedUsers({ SEED_ADMIN_PASSWORD: 'change-me' }),
      ).toThrow(/SEED_ADMIN_PASSWORD environment variable is required/);
      expect(() =>
        buildSeedUsers({ SEED_ADMIN_PASSWORD: ' change-me ' }),
      ).toThrow(/SEED_ADMIN_PASSWORD environment variable is required/);
    });

    it('throws when SEED_USER_PASSWORD is missing/undefined', () => {
      expect(() =>
        buildSeedUsers({ SEED_ADMIN_PASSWORD: 'SecureAdminPassword123' }),
      ).toThrow(/SEED_USER_PASSWORD environment variable is required/);
    });

    it('throws when SEED_USER_PASSWORD is empty or only whitespace', () => {
      expect(() =>
        buildSeedUsers({
          SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
          SEED_USER_PASSWORD: '',
        }),
      ).toThrow(/SEED_USER_PASSWORD environment variable is required/);
      expect(() =>
        buildSeedUsers({
          SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
          SEED_USER_PASSWORD: '   ',
        }),
      ).toThrow(/SEED_USER_PASSWORD environment variable is required/);
    });

    it('throws when SEED_USER_PASSWORD is "change-me"', () => {
      expect(() =>
        buildSeedUsers({
          SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
          SEED_USER_PASSWORD: 'change-me',
        }),
      ).toThrow(/SEED_USER_PASSWORD environment variable is required/);
      expect(() =>
        buildSeedUsers({
          SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
          SEED_USER_PASSWORD: ' change-me ',
        }),
      ).toThrow(/SEED_USER_PASSWORD environment variable is required/);
    });

    it('throws when SEED_ADMIN_EMAIL collides with user email', () => {
      expect(() =>
        buildSeedUsers({
          SEED_ADMIN_EMAIL: 'user1@smartcs.com',
          SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
          SEED_USER_PASSWORD: 'SecureUserPassword123',
        }),
      ).toThrow(/Duplicate seed user email.*SEED_ADMIN_EMAIL/);
    });

    it('throws when SEED_ADMIN_EMAIL collides with user email with different case and spaces', () => {
      expect(() =>
        buildSeedUsers({
          SEED_ADMIN_EMAIL: '  USER1@SmartCS.com  ',
          SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
          SEED_USER_PASSWORD: 'SecureUserPassword123',
        }),
      ).toThrow(/Duplicate seed user email.*SEED_ADMIN_EMAIL/);
    });

    it('defaults admin email to admin@smartcs.com when SEED_ADMIN_EMAIL is not set', () => {
      const users = buildSeedUsers({
        SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
        SEED_USER_PASSWORD: 'SecureUserPassword123',
      });
      expect(users).toHaveLength(2);
      const admin = users.find((u) => u.role === UserRole.ADMIN);
      expect(admin).toBeDefined();
      expect(admin?.email).toBe('admin@smartcs.com');
      expect(admin?.password).toBe('SecureAdminPassword123');
    });

    it('trims and lowercases SEED_ADMIN_EMAIL when set', () => {
      const users = buildSeedUsers({
        SEED_ADMIN_EMAIL: '  NewAdmin@SmartCS.COM  ',
        SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
        SEED_USER_PASSWORD: 'SecureUserPassword123',
      });
      const admin = users.find((u) => u.role === UserRole.ADMIN);
      expect(admin?.email).toBe('newadmin@smartcs.com');
    });

    it('throws when SEED_ADMIN_EMAIL is invalid (empty or missing @)', () => {
      expect(() =>
        buildSeedUsers({
          SEED_ADMIN_EMAIL: 'not-an-email',
          SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
          SEED_USER_PASSWORD: 'SecureUserPassword123',
        }),
      ).toThrow(/Invalid SEED_ADMIN_EMAIL/);
      expect(() =>
        buildSeedUsers({
          SEED_ADMIN_EMAIL: '   ',
          SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
          SEED_USER_PASSWORD: 'SecureUserPassword123',
        }),
      ).toThrow(/Invalid SEED_ADMIN_EMAIL/);
    });

    it('sets user1 password from SEED_USER_PASSWORD', () => {
      const users = buildSeedUsers({
        SEED_ADMIN_PASSWORD: 'SecureAdminPassword123',
        SEED_USER_PASSWORD: 'CustomUserPassword456',
      });
      const user1 = users.find((u) => u.email === 'user1@smartcs.com');
      expect(user1).toBeDefined();
      expect(user1?.role).toBe(UserRole.USER);
      expect(user1?.fullName).toBe('User One');
      expect(user1?.password).toBe('CustomUserPassword456');
    });
  });

  describe('findRoleConflicts', () => {
    it('returns empty array when there are no role conflicts', () => {
      const existing = [
        { email: 'admin@smartcs.com', role: UserRole.ADMIN },
        { email: 'user1@smartcs.com', role: UserRole.USER },
      ];
      const seed = [
        { email: 'admin@smartcs.com', role: UserRole.ADMIN },
        { email: 'user1@smartcs.com', role: UserRole.USER },
      ];
      expect(findRoleConflicts(existing, seed)).toEqual([]);
    });

    it('returns empty array when existing users list is empty', () => {
      const seed = [
        { email: 'admin@smartcs.com', role: UserRole.ADMIN },
        { email: 'user1@smartcs.com', role: UserRole.USER },
      ];
      expect(findRoleConflicts([], seed)).toEqual([]);
    });

    it('detects role conflict when user exists with a different role', () => {
      const existing = [{ email: 'admin@smartcs.com', role: UserRole.USER }];
      const seed = [{ email: 'admin@smartcs.com', role: UserRole.ADMIN }];
      const conflicts = findRoleConflicts(existing, seed);
      expect(conflicts).toHaveLength(1);
      expect(conflicts[0]).toEqual({
        email: 'admin@smartcs.com',
        existingRole: UserRole.USER,
        expectedRole: UserRole.ADMIN,
      });
    });

    it('matches email case-insensitively', () => {
      const existing = [{ email: 'ADMIN@smartcs.COM', role: UserRole.USER }];
      const seed = [{ email: 'admin@smartcs.com', role: UserRole.ADMIN }];
      const conflicts = findRoleConflicts(existing, seed);
      expect(conflicts).toHaveLength(1);
      expect(conflicts[0].existingRole).toBe(UserRole.USER);
      expect(conflicts[0].expectedRole).toBe(UserRole.ADMIN);
    });
  });
});
