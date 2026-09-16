# @omnexa/contracts

Generated TypeScript types from the OMNEXA OpenAPI specification.

## Regeneration Workflow

When the backend API contract changes:

1. Update the OpenAPI specification in `openapi.yaml`
2. Run the generation script:
   ```bash
   npm run generate
   ```
3. Review the generated changes in `src/index.ts`
4. Commit both `openapi.yaml` and `src/index.ts`

## Drift Detection

CI runs a drift check to ensure the committed types match the OpenAPI spec:

```bash
npm run check
```

If drift is detected, the build fails. Regenerate and commit the updated types to resolve.

## Usage

Import types in the frontend:

```typescript
import type { HealthResponse, JobListResponse, JobStatus } from '@omnexa/contracts';
```

## Versioning

The contract version matches the API version. Breaking changes require a major version bump of this package and coordinated deployment with the API.