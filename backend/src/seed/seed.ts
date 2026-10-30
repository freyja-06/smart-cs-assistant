import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { DataSource } from 'typeorm';
import bcrypt from 'bcryptjs';
import { ENTITIES, User, Product } from '../entities/index.js';
import { SEED_USERS, SEED_PRODUCTS } from './seed-data.js';

// Load .env if present using Node 24 native process.loadEnvFile
if (typeof process.loadEnvFile === 'function') {
  const candidateEnvPaths = [
    resolve(process.cwd(), '.env'),
    resolve(process.cwd(), 'backend/.env'),
  ];
  for (const envPath of candidateEnvPaths) {
    if (existsSync(envPath)) {
      try {
        process.loadEnvFile(envPath);
      } catch {}
    }
  }
}

async function runSeed() {
  const databaseUrl = process.env.DATABASE_URL;
  if (!databaseUrl) {
    console.error(
      'Error: DATABASE_URL environment variable is required for seeding.',
    );
    process.exit(1);
  }

  const dataSource = new DataSource({
    type: 'postgres',
    url: databaseUrl,
    entities: ENTITIES,
    synchronize: true,
  });

  try {
    await dataSource.initialize();

    const userRepository = dataSource.getRepository(User);
    const productRepository = dataSource.getRepository(Product);

    let usersCreated = 0;
    let usersUpdated = 0;

    for (const seedUser of SEED_USERS) {
      const existingUser = await userRepository.findOne({
        where: { email: seedUser.email },
      });

      if (!existingUser) {
        const rawPassword =
          process.env[seedUser.passwordEnvVar] || seedUser.defaultPassword;
        const passwordHash = await bcrypt.hash(rawPassword, 10);
        const newUser = userRepository.create({
          email: seedUser.email,
          role: seedUser.role,
          fullName: seedUser.fullName,
          passwordHash,
        });
        await userRepository.save(newUser);
        usersCreated++;
      } else if (existingUser.role !== seedUser.role) {
        existingUser.role = seedUser.role;
        await userRepository.save(existingUser);
        usersUpdated++;
      }
    }

    let productsCreated = 0;
    let productsUpdated = 0;

    for (const item of SEED_PRODUCTS) {
      const existingProduct = await productRepository.findOne({
        where: { modelCode: item.modelCode },
      });

      if (!existingProduct) {
        const newProduct = productRepository.create({
          modelCode: item.modelCode,
          name: item.name,
          category: item.category,
          manufacturer: item.manufacturer,
        });
        await productRepository.save(newProduct);
        productsCreated++;
      } else {
        let changed = false;
        if (existingProduct.name !== item.name) {
          existingProduct.name = item.name;
          changed = true;
        }
        if (existingProduct.category !== item.category) {
          existingProduct.category = item.category;
          changed = true;
        }
        if (existingProduct.manufacturer !== item.manufacturer) {
          existingProduct.manufacturer = item.manufacturer;
          changed = true;
        }
        if (changed) {
          await productRepository.save(existingProduct);
          productsUpdated++;
        }
      }
    }

    console.log(
      `Seed complete: Users (${usersCreated} created, ${usersUpdated} updated); Products (${productsCreated} created, ${productsUpdated} updated).`,
    );

    await dataSource.destroy();
  } catch (error) {
    console.error('Seed failed:', error);
    if (dataSource.isInitialized) {
      await dataSource.destroy();
    }
    process.exit(1);
  }
}

await runSeed();
