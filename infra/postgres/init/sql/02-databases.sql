-- Databases of DATABASE_DESIGN.md §1 and base rights of §3.1.
-- app_owner owns both Kimoko databases (migrations only); no other role has rights on both.

CREATE DATABASE kimoko_private OWNER app_owner ENCODING 'UTF8' TEMPLATE template0;
CREATE DATABASE kimoko_public  OWNER app_owner ENCODING 'UTF8' TEMPLATE template0;
CREATE DATABASE keycloak       OWNER keycloak  ENCODING 'UTF8' TEMPLATE template0;

REVOKE ALL ON DATABASE kimoko_private FROM PUBLIC;
REVOKE ALL ON DATABASE kimoko_public  FROM PUBLIC;
REVOKE ALL ON DATABASE keycloak       FROM PUBLIC;

GRANT CONNECT ON DATABASE kimoko_private TO app_rw;
GRANT CONNECT ON DATABASE kimoko_public  TO publisher_writer, public_reader;
-- app_rw has no CONNECT on kimoko_public; publisher_writer and public_reader have none on
-- kimoko_private (tests/security/test_database_separation.py).

\connect kimoko_private
REVOKE CREATE ON SCHEMA public FROM PUBLIC;

\connect kimoko_public
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
