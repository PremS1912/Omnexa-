#!/usr/bin/env node
// Generate TypeScript types from OpenAPI specification for web app
// Run with: npm run contract:generate

import { execSync } from 'child_process';
import { resolve } from 'path';

try {
  console.log('Generating contract types...');
  execSync('npm run generate', {
    cwd: resolve(__dirname, '../../packages/contracts'),
    stdio: 'inherit',
  });
  console.log('Contract generation complete.');
} catch (error) {
  console.error('Contract generation failed:', error.message);
  process.exit(1);
}