USE ROLE {{ sch_role_persistent_circularity }};

-- Add REVENUE column to support coverage tracking by business impact
-- This allows calculating assessment coverage as percentage of total division/BA revenue
-- rather than just product count

ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
ADD COLUMN IF NOT EXISTS REVENUE NUMBER(20, 2) COMMENT 'Revenue for this item/group in local currency - used to calculate assessment coverage by business impact';
