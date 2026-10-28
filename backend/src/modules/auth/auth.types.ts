import { UserRole } from '../../entities/enums.js';

export interface JwtPayload {
  sub: string;
  email: string;
  role: UserRole;
  iat?: number;
  exp?: number;
}

export interface JwtUser {
  id: string;
  email: string;
  role: UserRole;
}
