#!/usr/bin/env node
// Check for contract drift in web app
// Run with: npm run contract:check

import { execFileSync } from 'child_process';
import { resolve } from 'path';
import { fileURLToPath } from 'url';

const __dirname = resolve(fileURLToPath(new URL('.', import.meta.url)));

try {
  console.log('Checking contract drift...');
  execFileSync(
    process.execPath,
    [resolve(__dirname, '../../../packages/contracts/scripts/check-drift.js')],
    {
      stdio: 'inherit',
    }
  );
  console.log('Contract drift check passed.');
} catch (error) {
  console.error('Contract drift check failed:', error.message);
  process.exit(1);
}
