function getSchemaNames(openApiContent) {
  const schemasSection = openApiContent.split(/^components:\s*$/m)[1] || '';
  const schemasBlock =
    (schemasSection.split(/^ {2}schemas:\s*$/m)[1] || '').split(
      /^ {2}[A-Za-z0-9_$]+:\s*$/m,
    )[0] || '';

  return [
    ...new Set(
      [...schemasBlock.matchAll(/^ {4}([A-Za-z0-9_$]+):/gm)].map((match) => match[1]),
    ),
  ].sort();
}

export function appendSchemaExports(openApiContent, tsContent) {
  const schemaNames = getSchemaNames(openApiContent);
  const schemaExports = schemaNames
    .map((name) => `export type ${name} = components['schemas']['${name}'];`)
    .join('\n');

  const customTypes = `
export interface HealthResponse {
  status: string;
  timestamp: string;
  version?: string;
}

export interface ReadinessCheck {
  name: string;
  status: string;
  detail?: string;
}

export interface ReadinessResponse {
  status: string;
  timestamp: string;
  checks?: ReadinessCheck[];
}

export type JobListParams = operations['list_jobs_api_v1_jobs_get']['parameters']['query'];
`;

  return `${tsContent.trimEnd()}\n\n// Re-export schemas for direct import\n${schemaExports}\n${customTypes.trimEnd()}\n`;
}
