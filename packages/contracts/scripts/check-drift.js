#!/usr/bin/env node
// Check for drift between committed types and regenerated types
// Run with: npm run check

import { readFileSync, existsSync } from 'fs';
import { resolve } from 'path';
import { fileURLToPath } from 'url';
import openapiTypescript from 'openapi-typescript';
import { createHash } from 'crypto';
import { appendSchemaExports } from '../add_reexports.mjs';

async function main() {
  const scriptDir = resolve(fileURLToPath(new URL('.', import.meta.url)));
  const rootDir = resolve(scriptDir, '..');
  const openApiPath = resolve(rootDir, 'openapi.yaml');
  const currentTypesPath = resolve(rootDir, 'src/index.ts');

  if (!existsSync(openApiPath)) {
    console.error('OpenAPI spec not found at', openApiPath);
    process.exit(1);
  }

  if (!existsSync(currentTypesPath)) {
    console.error('Current types not found at', currentTypesPath);
    process.exit(1);
  }

  console.log('Checking for contract drift...');

  try {
    const openApiContent = readFileSync(openApiPath, 'utf-8');
    const generatedTypes = appendSchemaExports(
      openApiContent,
      await openapiTypescript(openApiPath, {
        format: 'prettier',
        exportType: 'named',
        enum: 'const',
      }),
    );

    const currentTypes = readFileSync(currentTypesPath, 'utf-8');

    const normalize = (content) => content.replace(/\r\n/g, '\n').replace(/^\/\/.*\n/gm, '').trim();
    const currentHash = createHash('sha256').update(normalize(currentTypes)).digest('hex');
    const generatedHash = createHash('sha256').update(normalize(generatedTypes)).digest('hex');

    if (currentHash === generatedHash) {
      console.log('✓ No drift detected - contracts are in sync');
      process.exit(0);
    } else {
      console.error('✗ Contract drift detected!');
      console.error('The committed types in src/index.ts do not match the OpenAPI specification.');
      console.error('Run `npm run generate` in packages/contracts to regenerate and commit the changes.');
      process.exit(1);
    }
  } catch (error) {
    console.error('Failed to check drift:', error);
    process.exit(1);
  }
}

main();