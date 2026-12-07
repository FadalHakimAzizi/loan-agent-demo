-- Run by docker compose on the first start of the database volume.
-- The test suite uses this database, so tests never touch local development data.
CREATE DATABASE loan_agent_test;
