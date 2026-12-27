-- PostgreSQL initialization script for Twiggy Genie
-- Enables pgvector semantic retrieval extension and pg_trgm search acceleration
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
