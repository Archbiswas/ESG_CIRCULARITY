-- ============================================================================
-- Support Multiple Divisions Per Approver
-- ============================================================================
-- Purpose: Change T_CIRCULARITY_APPROVERS primary key to allow one approver
--          to validate assessments for multiple divisions
-- Author: System
-- Date: 2025-10-30
-- ============================================================================



-- ============================================================================
-- NOTES:
-- ============================================================================
--
-- BEFORE: One row per email address
-- Example:
--   seila.rodriguez-vilches@ch.abb.com | EL | ELDS
--
-- AFTER: Multiple rows per email address (one per division)
-- Example:
--   seila.rodriguez-vilches@ch.abb.com | EL | ELDS
--   seila.rodriguez-vilches@ch.abb.com | EL | ELSP
--
-- Existing data remains valid and unchanged
-- Batch upload CSV can now have duplicate emails with different divisions
-- Validation logic will check if user has access to ANY of their assigned divisions
-- ============================================================================


USE ROLE {{ sch_role_persistent_circularity }};

-- Step 1: Drop existing PRIMARY KEY constraint on APPROVER_EMAIL
ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
DROP PRIMARY KEY;

-- Step 2: Add composite PRIMARY KEY on (APPROVER_EMAIL, BUSINESS_AREA, DIVISION)
-- This allows same email to appear multiple times with different division assignments
ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
ADD PRIMARY KEY (APPROVER_EMAIL, BUSINESS_AREA, DIVISION);

