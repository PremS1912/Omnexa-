import '@testing-library/jest-dom';
import { vi } from 'vitest';

// Mock fetch globally
global.fetch = vi.fn();

// Set environment variables. Do NOT stub the whole `process` global:
// vitest workers use process.listeners/send etc., and replacing it
// crashes the worker (TypeError: process.listeners is not a function),
// failing CI even when every test passes.
vi.stubEnv('NEXT_PUBLIC_API_URL', '');
vi.stubEnv('NODE_ENV', 'test');
