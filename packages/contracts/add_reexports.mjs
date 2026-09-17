function getSchemaNames(openApiContent) {
  const schemasBlock = openApiContent.match(
    /^components:\s*\n  schemas:\s*\n((?:    .*\n)*)/m,
  )?.[1] ?? '';

  return [
    ...new Set(
      [...schemasBlock.matchAll(/^    ([A-Za-z_$][\w$]*):/gm)].map((match) => match[1]),
    ),
  ].sort();
}

export function appendSchemaExports(openApiContent, tsContent) {
  const schemaNames = getSchemaNames(openApiContent);
  const exports = schemaNames
    .map((name) => `export type ${name} = components['schemas']['${name}'];`)
    .join('\n');

  if (!exports) {
    return tsContent;
  }

  return `${tsContent.trimEnd()}\n\n// Re-export schemas for direct import\n${exports}\n`;
}
