import '@testing-library/jest-dom';
import { vi } from 'vitest';

// Mock fetch globally
global.fetch = vi.fn();

// Mock environment variables
vi.stubGlobal('process', {
  env: {
    NEXT_PUBLIC_API_URL: 'http://localhost:8000',
    NODE_ENV: 'test',
  },
});
