# Backup and Restore Runbook

**Status:** P33 Canonical Operational Standard

> **Reality check (2026-12-19):** there is no staging environment, no
> GHCR image promotion, and no automated backup schedule today. The
> only real deployment is the Render Blueprint
> ([deploy-render.md](deploy-render.md)) and/or single-host Compose
> (`infra/compose/docker-compose.prod.yml`). Sections below describing
> staging/GHCR/promotion are the target process, not current fact —
> do not cite them as evidence a step happened.


---

## 1. Overview & Policy

- **Engine:** PostgreSQL 16 with `pgvector` extension.
- **Backup Format:** PostgreSQL custom archive format (`pg_dump -Fc`), compressed, preserving table structures, blobless metadata, and vector indexes.
- **Frequency (target; NOT automated today):** nightly + pre-deployment snapshots. Until a scheduler exists, the owner runs `scripts/ops/backup.sh` manually / via their own cron, and Render free Postgres expiry makes this urgent (deploy-render.md).
- **Retention:**
  - Daily backups: 30 days.
  - Weekly backups: 90 days.
  - Monthly archives: 365 days.
- **Off-Host Storage:**
  - Backups must be copied to encrypted, access-restricted off-host cloud object storage (e.g. AWS S3 with KMS SSE or GCS with Customer-Managed Keys).
- **Restore Testing:**
  - Restores must be verified periodically against a disposable test/staging database instance.

---

## 2. Backup Execution

Use the canonical backup script `scripts/ops/backup.sh`:

```bash
export DATABASE_URL="postgresql://omnexa_user:PASSWORD@internal-db-host:5432/omnexa"
./scripts/ops/backup.sh /var/backups/omnexa
```

### Manual Backup Command Equivalent:
```bash
pg_dump "${DATABASE_URL}" \
  -Fc \
  --no-owner \
  --no-privileges \
  --file="/var/backups/omnexa/omnexa_$(date -u +%Y%m%dT%H%M%SZ).dump"

sha256sum "/var/backups/omnexa/omnexa_$(date -u +%Y%m%dT%H%M%SZ).dump" > "/var/backups/omnexa/omnexa_$(date -u +%Y%m%dT%H%M%SZ).dump.sha256"
```

---

## 3. Off-Host Synchronization

Encrypt and copy the backup and checksum file to isolated cloud storage:
```bash
# Example AWS CLI sync
aws s3 cp /var/backups/omnexa/ s3://omnexa-db-backups-encrypted/prod/ \
  --recursive \
  --sse aws:kms \
  --exclude "*" \
  --include "*.dump*"
```

---

## 4. Restore Execution

### Step 4.1: Checksum Verification
```bash
sha256sum -c omnexa_backup_TARGET.dump.sha256
```

### Step 4.2: Restore to Target Database
```bash
export TARGET_DATABASE_URL="postgresql://omnexa_user:PASSWORD@internal-target-host:5432/omnexa_disposable"
./scripts/ops/restore.sh /path/to/omnexa_backup_TARGET.dump
```

### Step 4.3: Validate Database Integrity
1. Connect via `psql` to check table existence and migration head:
   ```bash
   psql "${TARGET_DATABASE_URL}" -c "SELECT version_num FROM alembic_version;"
   ```
2. Verify row counts across core platform tables (e.g. `users`, `organizations`).

---

## 5. Security Checklist
- [ ] No real database credentials stored in script files or logs.
- [ ] Database network endpoints not exposed to the public internet.
- [ ] Backup dumps stored with AES-256 / KMS encryption at rest.
