import { describe, it, expect } from 'vitest';
import { Reflector } from '@nestjs/core';
import { ProductsController } from './products.controller.js';
import { JwtAuthGuard } from '../auth/jwt-auth.guard.js';
import { RolesGuard } from '../auth/roles.guard.js';
import { ROLES_KEY } from '../auth/roles.decorator.js';
import { UserRole } from '../../entities/enums.js';

describe('ProductsController metadata', () => {
  const reflector = new Reflector();

  it('has JwtAuthGuard and RolesGuard at class level', () => {
    const guards = Reflect.getMetadata('__guards__', ProductsController);
    expect(guards).toBeDefined();
    expect(guards).toContain(JwtAuthGuard);
    expect(guards).toContain(RolesGuard);
  });

  it('protects POST, PATCH, and DELETE with ADMIN role', () => {
    const postRoles = reflector.get<UserRole[]>(
      ROLES_KEY,
      ProductsController.prototype.create,
    );
    const patchRoles = reflector.get<UserRole[]>(
      ROLES_KEY,
      ProductsController.prototype.update,
    );
    const deleteRoles = reflector.get<UserRole[]>(
      ROLES_KEY,
      ProductsController.prototype.remove,
    );

    expect(postRoles).toEqual([UserRole.ADMIN]);
    expect(patchRoles).toEqual([UserRole.ADMIN]);
    expect(deleteRoles).toEqual([UserRole.ADMIN]);
  });

  it('allows all authenticated users on GET findAll and GET findOne (no roles metadata)', () => {
    const findAllRoles = reflector.get<UserRole[]>(
      ROLES_KEY,
      ProductsController.prototype.findAll,
    );
    const findOneRoles = reflector.get<UserRole[]>(
      ROLES_KEY,
      ProductsController.prototype.findOne,
    );

    expect(findAllRoles).toBeUndefined();
    expect(findOneRoles).toBeUndefined();
  });
});
