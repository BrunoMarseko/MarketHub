# MarketHub Database Backup and Disaster Recovery

## Objective

Demonstrate that the PostgreSQL database can be backed up
and restored without modifying the original database.

## Environment

- PostgreSQL 17.12
- Docker
- Windows PowerShell
- Alembic migration: 0006_indexes
- 30 business tables
- 7 database views

## Backup Strategy

PostgreSQL pg_dump custom archives with compression.
Backups are stored outside version control.
SHA-256 checksums support backup integrity verification.

## Recovery Experiment 1

Date: December 10, 2026

- Backup duration: 1.6761917 seconds
- Restoration duration: 1.7173529 seconds
- Backup size: 6.304 MiB
- 20,000 customer orders recovered
- Ten reference table counts matched
- 235,001 records accounted for across those tables
- Twelve integrity checks passed
- Three optimization indexes restored
- Three of five permission checks passed

## Identified Problem

The benchmark database had not received the intended
security grants before the initial backup.

The security configuration script contained an overly
restrictive database allowlist.

The benchmark and recovery database names were added
to the SQL allowlist, and the Python security test
allowlist was extended for the recovery database.

## Recovery Experiment 2

Date: December 11, 2026

- Backup duration: 1.7773153 seconds
- Restoration duration: 1.6908227 seconds
- Backup size: 6,630,900 bytes
- 30 business tables restored
- 7 views restored
- 20,000 customer orders restored
- 30 table counts matched
- 3 optimization indexes restored
- 12 integrity checks passed
- 5 automatic permission checks passed
- No manual security provisioning after restoration

## Recovery Procedure

1. Create a custom-format pg_dump archive.
2. Copy the archive to protected backup storage.
3. Generate a SHA-256 checksum.
4. Ensure the required PostgreSQL roles exist.
5. Create an empty recovery database.
6. Restore using pg_restore with exit-on-error
   and single-transaction options.
7. Compare source and recovered table counts.
8. Execute database and coupon integrity audits.
9. Verify restored indexes and access permissions.

## Limitations

- Recovery was conducted within the same PostgreSQL cluster.
- Cluster-wide roles and passwords require separate recovery.
- Matching table counts does not establish field-level identity.
- Local backups require separate storage for disk failure protection.
- Point-in-time recovery has not been implemented.
- Measured restoration time is not a complete service recovery time.

## Conclusion

The experiment demonstrates successful logical database
recovery while preserving the tested schema, record counts,
integrity constraints, indexes and object-level permissions.
