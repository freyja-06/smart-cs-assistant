import { api as client } from '../lib/api';

// Preserve the existing products service's data-only return shape.
export const api = {
  async get<T>(endpoint: string): Promise<T> {
    return (await client.get<T>(endpoint)).data;
  },
  async post<T>(endpoint: string, data: unknown): Promise<T> {
    return (await client.post<T>(endpoint, data)).data;
  },
};
