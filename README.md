# MarketHub

A database-driven multi-vendor e-commerce marketplace.

## Overview

MarketHub is a Database Systems term project developed
at National Dong Hwa University (NDHU), Taiwan.

The project demonstrates relational database design,
transaction management, concurrency control, database
integrity, query optimization and full-stack development.

## Technology Stack

- PostgreSQL 17
- Python 3.14
- FastAPI
- SQLAlchemy
- Alembic
- Psycopg
- Docker
- Pytest
- React and TypeScript (planned)

## Database Architecture

- 30 relational business tables
- 7 database views
- 6 version-controlled schema migrations
- Primary and foreign key constraints
- Recursive category relationships
- Database functions and triggers
- Transactional multi-vendor checkout
- Inventory management
- Order fulfillment and refunds
- Concurrent transaction protection
- Multi-currency support
- Financial reporting

## Verified Testing Results

- 49 database integration tests passed
- 3 concurrent transaction tests passed
- 4 database security tests passed
- 12 integrity checks with zero violations
- 6 query performance experiments completed

## Benchmark Dataset

| Entity | Records |
|---|---:|
| Users | 5,100 |
| Stores | 100 |
| Products | 10,000 |
| Product variants | 20,000 |
| Inventory | 20,000 |
| Orders | 20,000 |
| Seller orders | 39,801 |
| Order items | 40,000 |
| Payments | 20,000 |
| Inventory movements | 60,000 |

Database size: 76 MB.

All benchmark data is synthetic.

## Query Performance Results

| Query | Before (ms) | After (ms) | Speedup |
|---|---:|---:|---:|
| Product name | 0.361 | 0.011 | 32.82x |
| Customer history | 0.019 | 0.010 | 1.90x |
| Seller history | 0.180 | 0.015 | 12.00x |
| Low stock | 0.721 | 0.707 | 1.02x |
| JSONB attributes | 1.904 | 0.095 | 20.04x |

Financial reporting baseline: 23.471 ms.

Results represent controlled PostgreSQL experiments.
Three benchmark-validated indexes are permanently installed through Migration 006.

## Development Progress

- [x] Project planning
- [x] Database design
- [x] Development environment
- [x] Database schema implementation
- [x] Database integration testing
- [x] Concurrency testing
- [x] Benchmark dataset generation
- [x] Index performance experiments
- [x] Permanent index optimization
- [x] Coupon checkout integration
- [x] Database security hardening
- [x] Backup and recovery
- [ ] Backend API development
- [ ] Frontend development
- [ ] System integration
- [ ] Final documentation

## Author

Thubelihle Bruno Maseko

Computer Science and Information Engineering

National Dong Hwa University, Taiwan




## Database Recovery Results

- Three source databases backed up successfully.
- 56 automated database test cases passed.
- Benchmark recovery completed in 1.691 seconds.
- All 30 business table counts matched.
- Twelve recovery integrity checks passed.
- Three performance indexes restored.
- Five automatic security permission checks passed.
- SHA-256 backup checksums generated.

See [Database Recovery Documentation](docs/DATABASE_RECOVERY.md).


## FastAPI Foundation Results

- FastAPI application with OpenAPI 3.1 documentation.
- Swagger UI and ReDoc available.
- Four operational REST API endpoints.
- Restricted PostgreSQL runtime account.
- English and Traditional Chinese category support.
- Product filtering and pagination.
- Three automated API tests passed.
- Live PostgreSQL connectivity verified.


## Authentication and Identity Management

- Secure customer registration and login.
- Argon2id password hashing.
- JWT access tokens with 15-minute expiration.
- Seven-day refresh sessions with token rotation.
- Hashed refresh-token storage.
- Immediate session revocation.
- Password changes invalidate existing sessions.
- Concurrent refresh-token protection.
- Dedicated authentication database role.
- Restricted non-login registration function owner.
- Server-controlled customer role assignment.
- 12 API tests passed in 1.18 seconds.
- 49 database regression tests passed in 2.17 seconds.


## Role-Based Authorization

- Four application roles: customer, seller, admin and logistics.
- Reusable role-based authorization dependencies.
- Customer order ownership enforcement.
- Seller store ownership enforcement.
- Support for multiple role memberships.
- Administrator-only role information endpoint.
- HTTP 401 for unauthenticated requests.
- HTTP 403 for insufficient permissions.
- HTTP 404 for inaccessible owned resources.
- Revoked session protection.
- 17 new authorization tests passed.
- 29 total API tests passed in 1.55 seconds.

## Catalogue and Seller Management

- Public product search and filtering.
- Currency-aware price filtering and sorting.
- Product and store detail endpoints.
- Seller-owned store management.
- Product creation, editing and archival.
- Product variant and SKU management.
- Automatic inventory initialization.
- Transactional inventory adjustments.
- Inventory movement history.
- Seller resource ownership enforcement.
- Restricted database column privileges.
- Live PostgreSQL catalogue lifecycle verification.
- 28 new catalogue and seller management tests passed.
- 57 total API tests passed in 2.44 seconds.

## Shopping Cart and Checkout

- Customer shopping cart and address management.
- Automatic cart creation and default address enforcement.
- Customer resource ownership validation.
- Shared pricing engine for checkout previews and purchases.
- Multi-vendor order splitting.
- Multi-currency conversion and currency-specific rounding.
- Coupon validation and redemption.
- Simulated payments and failure handling.
- Transactional inventory deductions.
- Idempotent checkout requests.
- Customer order item and payment retrieval.
- 12 new API operations.
- 25 new cart and checkout tests passed.
- 82 total API tests passed in 3.49 seconds.
- 49 database regression tests passed in 1.99 seconds.
- 4 database security tests passed.
- Payments are simulated; shipping fees and taxes are excluded.

## Order Fulfillment

- 20 role-specific fulfillment API operations.
- Customer, seller, logistics and administrator access policies.
- Independent seller order lifecycles.
- Ownership-scoped order access.
- Shipment creation and tracking information.
- Delivery and completion confirmation.
- Transactional cancellation and simulated refunds.
- Automatic inventory restoration.
- Idempotent cancellation.
- Order status history and audit logging.
- 28 new fulfillment API tests, including live PostgreSQL integration.
- 110 API tests and 55 database tests verified.
- No additional database migrations or permissions required.
- External carrier tracking and real payment refunds are not implemented.

## Analytics and Reporting

- 13 reporting API endpoints.
- Seven reusable PostgreSQL reporting views.
- Marketplace and seller revenue aggregation.
- Currency-separated financial reporting.
- UTC-based daily sales reporting.
- Coupon-adjusted revenue and commission calculations.
- Cancellation and refund analysis.
- Seller earnings calculations.
- Inventory reconciliation and low-stock reporting.
- Product ratings and order status distribution.
- Ownership-scoped seller analytics.
- Decimal monetary precision.
- Read-only reporting view permissions.
- 32 analytics tests, including live PostgreSQL integration.
- 142 API tests and 55 database tests verified.
- All 12 database integrity checks passed.
- No additional database migrations required.
