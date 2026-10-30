import { ProductCategory, UserRole } from '../entities/enums.js';

export interface SeedUser {
  email: string;
  role: UserRole;
  fullName: string;
  passwordEnvVar: 'SEED_ADMIN_PASSWORD' | 'SEED_USER_PASSWORD';
  defaultPassword: string;
}

export const SEED_USERS: SeedUser[] = [
  {
    email: 'admin@smartcs.com',
    role: UserRole.ADMIN,
    fullName: 'Admin',
    passwordEnvVar: 'SEED_ADMIN_PASSWORD',
    defaultPassword: 'Admin@123456',
  },
  {
    email: 'user1@smartcs.com',
    role: UserRole.USER,
    fullName: 'User One',
    passwordEnvVar: 'SEED_USER_PASSWORD',
    defaultPassword: 'User@123456',
  },
];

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
