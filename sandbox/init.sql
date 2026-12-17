\set ON_ERROR_STOP on
\getenv provision SANDBOX_PROVISION_PASSWORD
\getenv executor SANDBOX_EXECUTION_PASSWORD
SELECT pg_catalog.set_config('schemapilot.provision', :'provision', false) AS configured_provision,
       pg_catalog.set_config('schemapilot.execution', :'executor', false) AS configured_execution \gset
\unset provision
\unset executor
\unset configured_provision
\unset configured_execution
DO $init$
BEGIN
    IF length(current_setting('schemapilot.provision')) < 20
        OR length(current_setting('schemapilot.execution')) < 20
        OR current_setting('schemapilot.provision') = current_setting('schemapilot.execution') THEN
        RAISE EXCEPTION 'Use distinct sandbox passwords of at least 20 characters';
    END IF;
    EXECUTE format('CREATE ROLE schemapilot_sandbox_provisioner LOGIN NOSUPERUSER CREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 4 PASSWORD %L', current_setting('schemapilot.provision'));
    EXECUTE format('CREATE ROLE schemapilot_sandbox_executor LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 3 PASSWORD %L', current_setting('schemapilot.execution'));
END
$init$;
RESET schemapilot.provision;
RESET schemapilot.execution;
ALTER ROLE schemapilot_sandbox_executor SET temp_file_limit = '8MB';
ALTER ROLE schemapilot_sandbox_executor SET work_mem = '2MB';
ALTER ROLE schemapilot_sandbox_executor SET maintenance_work_mem = '16MB';
REVOKE CONNECT, TEMP ON DATABASE schemapilot_sandbox_control FROM PUBLIC;
REVOKE CONNECT ON DATABASE postgres FROM PUBLIC;
REVOKE CONNECT ON DATABASE template1 FROM PUBLIC;
GRANT CONNECT ON DATABASE schemapilot_sandbox_control TO schemapilot_sandbox_provisioner;
CREATE SCHEMA sandbox_guard;
REVOKE ALL ON SCHEMA sandbox_guard FROM PUBLIC;
CREATE TABLE sandbox_guard.marker (signature text NOT NULL);
INSERT INTO sandbox_guard.marker VALUES ('schemapilot-phase8-disposable-v1');
GRANT USAGE ON SCHEMA sandbox_guard TO schemapilot_sandbox_provisioner;
GRANT SELECT ON sandbox_guard.marker TO schemapilot_sandbox_provisioner;
