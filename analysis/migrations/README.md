The Alembic environment reads `ANALYSIS_DATABASE_URL` (or `DATABASE_URL`).

Migrations in this directory own only the `analysis` schema. Capture tables are
read by the analysis runtime but are never created, altered, or dropped here.
