import '@testing-library/jest-dom';
import { vi } from 'vitest';

// Mock fetch globally
global.fetch = vi.fn();

// Mock environment variables
vi.stubGlobal('process', {
  env: {
    NEXT_PUBLIC_API_URL: '',
    NODE_ENV: 'test',
  },
});
