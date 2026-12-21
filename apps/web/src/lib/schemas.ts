import { z } from 'zod';

/**
 * Runtime validation for API responses (H10 / blind-cast fix).
 *
 * Schemas are deliberately permissive: they require only the fields
 * the UI dereferences, and `.passthrough()` keeps every other field
 * the API sends. A shape drift therefore fails loudly as an
 * `invalid_response` ApiError that panels render as an error state,
 * instead of white-screening on an undefined property access.
 */

const loose = <T extends z.ZodRawShape>(shape: T) => z.object(shape).passthrough();

export const tokenPairSchema = loose({
  access_token: z.string().min(1),
  // The refresh token is cookie-only; backend returns
  // `refresh_token: null` in the body (older builds omitted it or
  // returned a string). All three shapes must validate.
  refresh_token: z.string().nullable().optional(),
  token_type: z.string().optional(),
  expires_in: z.number().optional(),
});

export const messageResponseSchema = loose({ message: z.string() });

export const registerResponseSchema = loose({
  user: loose({ id: z.string(), email: z.string() }),
  organization: loose({ id: z.string(), name: z.string(), slug: z.string() }),
  tokens: tokenPairSchema,
});

export const userSummarySchema = loose({
  id: z.string(),
  email: z.string(),
  first_name: z.string().nullable().optional(),
  last_name: z.string().nullable().optional(),
  organizations: z
    .array(
      loose({
        id: z.string(),
        name: z.string(),
        slug: z.string(),
        role: z.string().optional(),
      })
    )
    .optional(),
});

export const organizationsSchema = loose({
  organizations: z.array(
    loose({
      id: z.string(),
      name: z.string(),
      slug: z.string(),
      role: z.string().optional(),
    })
  ),
});

export const healthSchema = loose({
  status: z.string(),
  timestamp: z.string(),
  version: z.string().nullable().optional(),
});

export const readinessSchema = loose({
  status: z.string(),
  timestamp: z.string(),
  checks: z
    .array(
      loose({ name: z.string(), status: z.string(), detail: z.string().nullable().optional() })
    )
    .nullable()
    .optional(),
});

export const jobListSchema = loose({
  items: z.array(
    loose({
      id: z.string(),
      type: z.string(),
      status: z.string(),
      created_at: z.string(),
      updated_at: z.string(),
      progress: z.number().nullable().optional(),
    })
  ),
  has_more: z.boolean(),
  next_cursor: z.string().nullable().optional(),
});

export const agentRunSchema = loose({ id: z.string(), status: z.string() });
export const agentRunListSchema = z.array(agentRunSchema);

export const agentDefinitionSchema = loose({ id: z.string(), name: z.string() });
export const agentDefinitionListSchema = z.array(agentDefinitionSchema);

export const delegationListSchema = z.array(
  loose({ id: z.string(), child_run_id: z.string(), status: z.string() })
);

export const agentStepListSchema = z.array(loose({ id: z.string(), action: z.string() }));

export const storedFileSchema = loose({ id: z.string(), filename: z.string() });
export const storedFileListSchema = z.array(storedFileSchema);

export const indexFileSchema = loose({
  file_id: z.string(),
  filename: z.string(),
  chunk_count: z.number(),
});

export const ragStatusSchema = loose({
  embedding_provider: z.string(),
  embedding_model: z.string(),
  embedding_is_dev_fallback: z.boolean(),
  vector_storage: z.string(),
  pgvector_available: z.boolean(),
  chunk_size_chars: z.number(),
  chunk_overlap_chars: z.number(),
});

export const retrieveSchema = loose({
  query: z.string(),
  results: z.array(
    loose({
      score: z.number(),
      text: z.string(),
      citation: loose({
        file_id: z.string(),
        filename: z.string(),
        chunk_id: z.string(),
        chunk_index: z.number(),
        char_start: z.number(),
        char_end: z.number(),
      }),
    })
  ),
});

const memoryRecordSchema = loose({
  id: z.string(),
  content: z.string(),
  kind: z.string(),
});

export const memoryListSchema = loose({
  items: z.array(memoryRecordSchema),
  total: z.number(),
});

export const memorySearchSchema = loose({
  items: z.array(memoryRecordSchema),
  total: z.number(),
});

export const memoryRecordResponseSchema = memoryRecordSchema;

export const conversationSchema = loose({ id: z.string() });

export const conversationListSchema = loose({
  items: z.array(conversationSchema),
  has_more: z.boolean().optional(),
});

export const messageSchema = loose({ id: z.string(), role: z.string() });

export const messageListSchema = loose({
  items: z.array(messageSchema),
  has_more: z.boolean().optional(),
});

export const providerListSchema = z.array(
  loose({
    id: z.string(),
    name: z.string(),
    display_name: z.string(),
    is_active: z.boolean(),
  })
);

export const searchStatusSchema = loose({
  available: z.boolean(),
  provider: z.string().nullable().optional(),
  reason: z.string().nullable().optional(),
});

export const streamEventSchema = loose({
  event: z.string().optional(),
  content: z.string().optional(),
  error: z.string().optional(),
});

// Self-healing status (GET /api/v1/self-healing/status, and the same
// shape plus `incident` from POST /api/v1/self-healing/diagnose).
// Backend emits status 'unknown' before first probe and
// provider: null when no provider is configured; both must render
// as a degraded card, not an invalid_response error. Every other
// field is nullable/optional so a partial payload still renders.
export const selfHealingStatusSchema = loose({
  status: z.enum(['healthy', 'degraded', 'down', 'unknown']),
  provider: z.string().nullable().optional(),
  error_class: z.string().nullable().optional(),
  detail: z.string().nullable().optional(),
  owner_action: z.string().nullable().optional(),
  guidance_url: z.string().nullable().optional(),
  circuit_state: z.string().nullable().optional(),
  last_checked_at: z.string().nullable().optional(),
  last_auto_fix: z.string().nullable().optional(),
  last_incident: z.record(z.unknown()).nullable().optional(),
  incident: z.record(z.unknown()).nullable().optional(),
});
