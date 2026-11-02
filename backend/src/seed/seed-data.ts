import { ProductCategory, UserRole } from '../entities/enums.js';

export interface SeedUser {
  email: string;
  role: UserRole;
  fullName: string;
  password: string;
}

export interface RoleConflict {
  email: string;
  existingRole: UserRole;
  expectedRole: UserRole;
}

function validateRequiredPassword(
  varName: string,
  value: string | undefined,
): string {
  if (!value || value.trim() === '' || value.trim() === 'change-me') {
    throw new Error(
      `${varName} environment variable is required and cannot be empty or "change-me". Please set a secure password.`,
    );
  }
  return value;
}

export function buildSeedUsers(
  env: Record<string, string | undefined> = process.env,
): SeedUser[] {
  let adminEmail = 'admin@smartcs.com';
  if (env.SEED_ADMIN_EMAIL !== undefined) {
    const trimmedEmail = env.SEED_ADMIN_EMAIL.trim().toLowerCase();
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      throw new Error(
        `Invalid SEED_ADMIN_EMAIL "${env.SEED_ADMIN_EMAIL}": must be a non-empty email address containing "@".`,
      );
    }
    adminEmail = trimmedEmail;
  }

  const userEmail = 'user1@smartcs.com';
  if (adminEmail === userEmail) {
    throw new Error(
      `Duplicate seed user email "${adminEmail}": SEED_ADMIN_EMAIL collides with seed user email "${userEmail}". Admin and user emails must be distinct.`,
    );
  }

  const adminPassword = validateRequiredPassword(
    'SEED_ADMIN_PASSWORD',
    env.SEED_ADMIN_PASSWORD,
  );
  const userPassword = validateRequiredPassword(
    'SEED_USER_PASSWORD',
    env.SEED_USER_PASSWORD,
  );

  return [
    {
      email: adminEmail,
      role: UserRole.ADMIN,
      fullName: 'Admin',
      password: adminPassword,
    },
    {
      email: userEmail,
      role: UserRole.USER,
      fullName: 'User One',
      password: userPassword,
    },
  ];
}

export function findRoleConflicts(
  existingUsers: Array<{ email: string; role: UserRole }>,
  seedUsers: Array<{ email: string; role: UserRole }>,
): RoleConflict[] {
  const existingMap = new Map<string, UserRole>();
  for (const user of existingUsers) {
    existingMap.set(user.email.toLowerCase(), user.role);
  }

  const conflicts: RoleConflict[] = [];
  for (const seed of seedUsers) {
    const existingRole = existingMap.get(seed.email.toLowerCase());
    if (existingRole !== undefined && existingRole !== seed.role) {
      conflicts.push({
        email: seed.email,
        existingRole,
        expectedRole: seed.role,
      });
    }
  }

  return conflicts;
}

export interface SeedProduct {
  modelCode: string;
  name: string;
  category: ProductCategory;
  manufacturer: string;
}

export const SEED_PRODUCTS: SeedProduct[] = [
  {
    modelCode: 'T2310VBTN',
    name: 'Máy giặt lồng đứng LG Inverter 10kg màu đen T2310VBTN',
    category: ProductCategory.WASHING_MACHINE,
    manufacturer: 'LG',
  },
  {
    modelCode: 'F2515SNTG',
    name: 'Máy giặt lồng ngang LG AI DD™ Inverter 15kg màu đen F2515SNTG',
    category: ProductCategory.WASHING_MACHINE,
    manufacturer: 'LG',
  },
  {
    modelCode: 'T2516DX5G',
    name: 'Máy giặt lồng đứng LG AI DD™ Inverter 16kg màu Than ánh kim T2516DX5G',
    category: ProductCategory.WASHING_MACHINE,
    manufacturer: 'LG',
  },
  {
    modelCode: 'CU/CS-XU9BKH-8',
    name: 'Panasonic Điều hoà - Máy lạnh Một chiều Inverter AERO XU Cao cấp CU/CS-XU9BKH-8 (1,0 HP)',
    category: ProductCategory.AIR_CONDITIONER,
    manufacturer: 'Panasonic',
  },
  {
    modelCode: 'CU/CS-U12BKH-8',
    name: 'Panasonic Điều hoà - máy lạnh Một chiều Inverter dòng U Cao cấp CU/CS-U12BKH-8 (1,5 HP)',
    category: ProductCategory.AIR_CONDITIONER,
    manufacturer: 'Panasonic',
  },
  {
    modelCode: 'CU/CS-AU9BKH-8',
    name: 'Panasonic Điều hoà - Máy lạnh Một chiều Inverter Premier Edition AU Cao cấp CU/CS-AU9BKH-8 (1,0 HP)',
    category: ProductCategory.AIR_CONDITIONER,
    manufacturer: 'Panasonic',
  },
  {
    modelCode: 'HD9252/90',
    name: 'Philips HD9252/90',
    category: ProductCategory.FRYER,
    manufacturer: 'Philips',
  },
  {
    modelCode: 'HD9270/90',
    name: 'Philips HD9270/90',
    category: ProductCategory.FRYER,
    manufacturer: 'Philips',
  },
  {
    modelCode: 'TUF-AX4200',
    name: 'TUF Gaming AX4200',
    category: ProductCategory.NETWORK_DEVICE,
    manufacturer: 'ASUS',
  },
  {
    modelCode: 'RT-AX57',
    name: 'RT-AX57',
    category: ProductCategory.NETWORK_DEVICE,
    manufacturer: 'ASUS',
  },
];
