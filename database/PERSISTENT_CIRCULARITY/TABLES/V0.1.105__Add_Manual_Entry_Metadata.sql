USE ROLE {{ sch_role_persistent_circularity }};

-- Add temporary metadata columns for manual identifier entries
-- These columns store user-provided information when identifiers are not yet in dimension tables
-- (new products, sync delays, development products) until they can be verified

ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
ADD COLUMN IF NOT EXISTS TEMP_DIVISION VARCHAR(500);

ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
ADD COLUMN IF NOT EXISTS TEMP_BUSINESS_AREA VARCHAR(100);

ALTER TABLE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
ADD COLUMN IF NOT EXISTS TEMP_PRODUCT_GROUP VARCHAR(500);

-- Add comments for documentation
COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS.TEMP_DIVISION IS
'Temporary division provided by user for manual identifier entries (IDENTIFIER_SOURCE=MANUAL_ENTRY).
Replaced by actual dimension data once identifier is verified and synced.
Used for RLS validation of unverified identifiers.';

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS.TEMP_BUSINESS_AREA IS
'Temporary business area derived from TEMP_DIVISION (first 2 characters).
Replaced by actual dimension data once identifier is verified and synced.';

COMMENT ON COLUMN PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS.TEMP_PRODUCT_GROUP IS
'Optional product group description provided by user for context on manual entries.
Helps admins understand what the unverified identifier represents during review.';
