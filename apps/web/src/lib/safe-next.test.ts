import { describe, expect, it } from 'vitest';

import { safeNext } from './safe-next';

describe('safeNext', () => {
  it('allows same-origin paths', () => {
    expect(safeNext('/')).toBe('/');
    expect(safeNext('/agents')).toBe('/agents');
    expect(safeNext('/chat?x=1#y')).toBe('/chat?x=1#y');
    expect(safeNext('/files/my%20doc')).toBe('/files/my%20doc');
  });

  it('rejects open redirects', () => {
    expect(safeNext('//evil.example')).toBe('/');
    expect(safeNext('https://evil.example')).toBe('/');
    expect(safeNext('evil.example')).toBe('/');
    expect(safeNext('')).toBe('/');
    expect(safeNext(null)).toBe('/');
    expect(safeNext(undefined)).toBe('/');
  });

  it('rejects backslash variants browsers normalize to slashes', () => {
    expect(safeNext('/\\evil.example')).toBe('/');
    expect(safeNext('\\\\evil.example')).toBe('/');
    expect(safeNext('\\/evil.example')).toBe('/');
    expect(safeNext('/agents\\@evil.example')).toBe('/');
  });

  it('rejects encoded variants', () => {
    expect(safeNext('/%2f%2fevil.example')).toBe('/');
    expect(safeNext('/%5cevil.example')).toBe('/');
    expect(safeNext('/%09/evil.example')).toBe('/');
  });

  it('rejects whitespace and control characters', () => {
    expect(safeNext('/ agents')).toBe('/');
    expect(safeNext('/\n/agents')).toBe('/');
    expect(safeNext(' /agents')).toBe('/');
  });
});
