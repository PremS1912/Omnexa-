import fs from 'fs';
import yaml from 'yaml';

const spec = yaml.parse(fs.readFileSync('openapi.yaml', 'utf8'));
const schemas = spec.components?.schemas || {};
const lines = Object.entries(schemas)
  .map(([name]) => `export type ${name} = components['schemas']['${name}'];`)
  .join('\n');

const content = fs.readFileSync('src/index.ts', 'utf8');
const footer = `\n// Re-export schemas for direct import\n${lines}\n`;

fs.writeFileSync('src/index.ts', content + footer);
console.log('Added re-exports for', Object.keys(schemas).length, 'schemas');
