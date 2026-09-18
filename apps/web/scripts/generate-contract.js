#!/usr/bin/env node
// Generate TypeScript types from OpenAPI specification for web app
// Run with: npm run contract:generate

import { execFileSync } from 'child_process';
import { resolve } from 'path';
import { fileURLToPath } from 'url';

const __dirname = resolve(fileURLToPath(new URL('.', import.meta.url)));

try {
  console.log('Generating contract types...');
  execFileSync(
    process.execPath,
    [resolve(__dirname, '../../../packages/contracts/scripts/generate.js')],
    {
      stdio: 'inherit',
    }
  );
  console.log('Contract generation complete.');
} catch (error) {
  console.error('Contract generation failed:', error.message);
  process.exit(1);
}
