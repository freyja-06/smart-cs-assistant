import { existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { DataSource } from 'typeorm';
import bcrypt from 'bcryptjs';
import { ENTITIES, User, Product } from '../entities/index.js';
import {
  buildSeedUsers,
  findRoleConflicts,
  SEED_PRODUCTS,
  type SeedUser,
} from './seed-data.js';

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
  let seedUsers: SeedUser[];
  try {
    seedUsers = buildSeedUsers(process.env);
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    console.error(`Seed configuration error: ${message}`);
    process.exit(1);
  }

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
    // Mirrors app config (synchronize: true); migration strategy is a separate project decision
    synchronize: true,
  });

  try {
    await dataSource.initialize();

    let usersCreated = 0;
    let usersSkipped = 0;
    let productsCreated = 0;
    let productsUpdated = 0;

    await dataSource.transaction(async (manager) => {
      const userRepository = manager.getRepository(User);
      const productRepository = manager.getRepository(Product);

      // Check for existing users to detect role conflicts before any write
      const existingUsers: (User | null)[] = [];
      for (const u of seedUsers) {
        existingUsers.push(
          await userRepository.findOne({ where: { email: u.email } }),
        );
      }
      const existingFound = existingUsers.filter((u): u is User => u !== null);
      const conflicts = findRoleConflicts(existingFound, seedUsers);

      if (conflicts.length > 0) {
        for (const conflict of conflicts) {
          console.error(
            `Role conflict for "${conflict.email}": database has role "${conflict.existingRole}", but seed expects "${conflict.expectedRole}". Please resolve manually (e.g. inspect or delete the account) before re-running seed.`,
          );
        }
        throw new Error('Seed aborted due to role conflict.');
      }

      const existingEmailSet = new Set(
        existingFound.map((u) => u.email.toLowerCase()),
      );

      for (const seedUser of seedUsers) {
        if (!existingEmailSet.has(seedUser.email.toLowerCase())) {
          const passwordHash = await bcrypt.hash(seedUser.password, 10);
          const newUser = userRepository.create({
            email: seedUser.email,
            role: seedUser.role,
            fullName: seedUser.fullName,
            passwordHash,
          });
          await userRepository.save(newUser);
          usersCreated++;
        } else {
          usersSkipped++;
        }
      }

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
    });

    console.log(
      `Seed complete: Users (${usersCreated} created, ${usersSkipped} skipped); Products (${productsCreated} created, ${productsUpdated} updated).`,
    );

    await dataSource.destroy();
  } catch (error) {
    if (
      !(
        error instanceof Error &&
        error.message === 'Seed aborted due to role conflict.'
      )
    ) {
      console.error('Seed failed:', error);
    }
    if (dataSource.isInitialized) {
      await dataSource.destroy();
    }
    process.exit(1);
  }
}

await runSeed();
