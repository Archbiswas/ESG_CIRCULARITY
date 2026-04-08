-- V0.1.106: Add timestamp columns for better trackability
-- Purpose: Add CREATED_AT and LAST_MODIFIED columns to tables for audit trail
-- IMPORTANT: All timestamps stored as UTC (using TIMESTAMP_NTZ but populated with UTC from application/procedures)
-- Note: Using TIMESTAMP_NTZ to avoid issues with TIMESTAMP_TZ on HYBRID tables
USE ROLE {{ sch_role_persistent_circularity }};

-- ============================================================================
-- T_CIRCULARITY_APPROVERS: Add LAST_MODIFIED column
-- Already has ADDED_DATE for creation timestamp (WARNING: stores LA time, not UTC)
-- ============================================================================
ALTER TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
ADD COLUMN IF NOT EXISTS LAST_MODIFIED TIMESTAMP_NTZ;

ALTER TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
ADD COLUMN IF NOT EXISTS LAST_MODIFIED_BY VARCHAR(255);

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS.LAST_MODIFIED
IS 'Timestamp (UTC) of last update to approver record';

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS.LAST_MODIFIED_BY
IS 'User who last modified the approver record';

-- ============================================================================
-- T_CIRCULARITY_CHANGE_LOG: Add LAST_MODIFIED column
-- This is a HYBRID TABLE - cannot use complex DEFAULT clauses
-- Already has CHANGE_TIMESTAMP for creation timestamp (WARNING: stores LA time, not UTC)
-- ============================================================================
ALTER TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
ADD COLUMN IF NOT EXISTS LAST_MODIFIED TIMESTAMP_NTZ;

ALTER TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG
ADD COLUMN IF NOT EXISTS LAST_MODIFIED_BY VARCHAR(255);

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG.LAST_MODIFIED
IS 'Timestamp (UTC) of last update to change log entry (e.g., validation status change). Application must set with UTC.';

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG.LAST_MODIFIED_BY
IS 'User who last modified the change log entry';

-- ============================================================================
-- T_CIRCULARITY_AUDIT: Add LAST_MODIFIED column
-- Already has UPLOAD_TS, APPROVAL_TS, CONFIRMED_AT for specific events (WARNING: store LA time, not UTC)
-- ============================================================================
ALTER TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT
ADD COLUMN IF NOT EXISTS LAST_MODIFIED TIMESTAMP_NTZ;

ALTER TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT
ADD COLUMN IF NOT EXISTS LAST_MODIFIED_BY VARCHAR(255);

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT.LAST_MODIFIED
IS 'Timestamp (UTC) of last update to audit record. Application must set with UTC.';

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT.LAST_MODIFIED_BY
IS 'User who last modified the audit record';

-- ============================================================================
-- T_ABB_SITES_WASTE_TO_LANDFILL: Add CREATED_AT and LAST_MODIFIED columns
-- Currently has no timestamp tracking
-- ============================================================================
ALTER TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_ABB_SITES_WASTE_TO_LANDFILL
ADD COLUMN IF NOT EXISTS CREATED_AT TIMESTAMP_NTZ;

ALTER TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_ABB_SITES_WASTE_TO_LANDFILL
ADD COLUMN IF NOT EXISTS CREATED_BY VARCHAR(255);

ALTER TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_ABB_SITES_WASTE_TO_LANDFILL
ADD COLUMN IF NOT EXISTS LAST_MODIFIED TIMESTAMP_NTZ;

ALTER TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_ABB_SITES_WASTE_TO_LANDFILL
ADD COLUMN IF NOT EXISTS LAST_MODIFIED_BY VARCHAR(255);

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_ABB_SITES_WASTE_TO_LANDFILL.CREATED_AT
IS 'Timestamp (UTC) when site record was created. Application must set with UTC.';

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_ABB_SITES_WASTE_TO_LANDFILL.CREATED_BY
IS 'User who created the site record';

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_ABB_SITES_WASTE_TO_LANDFILL.LAST_MODIFIED
IS 'Timestamp (UTC) of last update to site record. Application must set with UTC.';

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_ABB_SITES_WASTE_TO_LANDFILL.LAST_MODIFIED_BY
IS 'User who last modified the site record';
