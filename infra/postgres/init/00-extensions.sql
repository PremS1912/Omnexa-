-- Enable required extensions
-- This script runs automatically on first database initialization

-- UUID generation (UUIDv7 via application, but uuid-ossp for compatibility)
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";

-- pgvector for embeddings (ADR-0009)
CREATE EXTENSION IF NOT EXISTS "vector";

-- Cryptographic functions for password hashing
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Additional useful extensions
CREATE EXTENSION IF NOT EXISTS "btree_gin";
CREATE EXTENSION IF NOT EXISTS "btree_gist";

-- Set default privileges for future tables
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON TABLES TO omnexa;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON SEQUENCES TO omnexa;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT ALL ON FUNCTIONS TO omnexa;