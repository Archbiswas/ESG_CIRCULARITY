-- V0.0.24__CREATE_CID_SYNC_PROCEDURE.sql
USE ROLE {{ sch_role_persistent_circularity }};

CREATE OR REPLACE PROCEDURE PERSISTENT_CIRCULARITY.USP_SYNC_CID_ASSESSMENTS("ACTIVITYLOGID" NUMBER(38,0), "TABLENAME" VARCHAR(16777216), "STOREDPROCNAME" VARCHAR(16777216))
RETURNS VARCHAR(16777216)
LANGUAGE SQL
EXECUTE AS CALLER
AS '

/*
---------------------------------------------------------------
OBJECT NAME: USP_SYNC_CID_ASSESSMENTS
---------------------------------------------------------------
CREATED BY: [Your Name]
CREATED DATE: [Current Date]
---------------------------------------------------------------
PURPOSE: Sync CID products from raw PERSISTENT_COMMON table to
         Circularity Assessments preserving user assessments
         NOTE: This only syncs CID records (HIERARCHY_MODEL = ''Offering Tree (CID)'')
---------------------------------------------------------------
AFFECTED TABLES:
TARGET: PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
SOURCE: PERSISTENT_COMMON."Dimension Product Line GPID CID"
----------------------------------------------------------------
*/

/*-----------------------------------------------------VARIABLE DECLARATION ---------------------------------*/
DECLARE
    SYSTIME TIMESTAMP_NTZ;
    EXCEPTION_CALL VARCHAR(16777216);
    REUSABLE_UPDATE_ACTIVITY_CALL VARCHAR(16777216);
    MODULE_NAME VARCHAR(500);
    LAYER VARCHAR(500);
    TABLE_NAME VARCHAR(500);
    SCHEMA_NAME VARCHAR(500);
    SOURCE_SCHEMA VARCHAR(500);
    SOURCE_TABLE VARCHAR(500);
    LOAD_TYPE VARCHAR(500);
    AUDIT_CALL_START VARCHAR(16777216);
    AUDIT_CALL_COM VARCHAR(16777216);
    AUDIT_CALL_FAIL VARCHAR(16777216);
    AUDITRET VARCHAR(500);
    RS RESULTSET;

BEGIN

    USE SCHEMA PERSISTENT_CIRCULARITY;

/*-----------------------------------------------------VARIABLE INITIALIZATION ---------------------------------*/

    -- IMPORTANT: Use UTC time to avoid account default timezone (LA time)
    SYSTIME := (SELECT CONVERT_TIMEZONE(''UTC'', CURRENT_TIMESTAMP()));
    LET DEFAULTUSERNAME := ''Dataload_User'';
    MODULE_NAME := ''CIRCULARITY'';
    LAYER := ''ASSESSMENT'';
    SCHEMA_NAME := ''PERSISTENT_CIRCULARITY'';
    SOURCE_SCHEMA := ''PERSISTENT_COMMON'';
    SOURCE_TABLE := ''"Dimension Product Line GPID CID"'';
    LOAD_TYPE := '''';
    AUDIT_CALL_START := '''';
    AUDIT_CALL_COM := '''';
    AUDIT_CALL_FAIL := '''';
    AUDITRET := '''';
    TABLE_NAME := CONCAT(:SCHEMA_NAME,''.'',:TABLENAME);

/*---------------------------------------------------------------------------------------------------------------------
/* SP Execution Logged with Status as STARTED */
---------------------------------------------------------------------------------------------------------------------*

/*-----------------------------------------------------MERGE STATEMENT ---------------------------------------------*/

-- Mark only CID records for deletion first (preserve GPID records)
UPDATE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
SET "Is Deleted" = TRUE
WHERE HIERARCHY_MODEL = ''Offering Tree (CID)'';

MERGE INTO PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS AS TARGET
USING (
    SELECT
        "C SID" AS CID,
        "CID Node Name" AS CID_NODE_NAME,
        "CID Tree Level" AS CID_TREE_LEVEL,
        "CID Parent CID" AS CID_PARENT_CID,
        "CID Tree Path" AS CID_TREE_PATH,
        "CID Department" AS CID_DEPARTMENT,
        "CID Business Unit" AS CID_BUSINESS_UNIT,
        LEFT("CID Department", 4) AS DIVISION_CODE,
        LEFT("CID Business Unit", 2) AS BA_CODE,
        "CID Product Line" AS CID_PRODUCT_LINE,
        "CID Product Code" AS CID_PRODUCT_CODE,
        "CID Product Desc" AS CID_PRODUCT_DESC,
        "CID Product Line 1 Code" AS CID_PL1_CODE,
        "CID Product Line 1 Desc" AS CID_PL1_DESC,
        "CID Product Line 2 Code" AS CID_PL2_CODE,
        "CID Product Line 2 Desc" AS CID_PL2_DESC,
        "CID Product Line 3 Code" AS CID_PL3_CODE,
        "CID Product Line 3 Desc" AS CID_PL3_DESC,
        "GP SID" AS RELATED_GP_ID,
        -- 8-level CID hierarchy columns
        "CID Node 1" AS CID_LEVEL_1,
        "CID Node 2" AS CID_LEVEL_2,
        "CID Node 3" AS CID_LEVEL_3,
        "CID Node 4" AS CID_LEVEL_4,
        "CID Node 5" AS CID_LEVEL_5,
        "CID Node 6" AS CID_LEVEL_6,
        "CID Node 7" AS CID_LEVEL_7,
        "CID Node 8" AS CID_LEVEL_8,
        FALSE AS "Is Deleted"
    FROM PERSISTENT_COMMON."Dimension Product Line GPID CID"
    WHERE "Source System" = ''MD_ABBPRODUCTS''
        AND "C SID" IS NOT NULL
        AND "C SID" != ''''  -- Only CID records
    -- PERFORMANCE FIX: Deduplicate CIDs to prevent MERGE cartesian explosion
    -- Source table has duplicates because it links CIDs to GP IDs (one row per CID-GPID pair)
    -- CID metadata is identical across duplicates, so we pick any one record per CID
    QUALIFY ROW_NUMBER() OVER (PARTITION BY "C SID" ORDER BY "C SID") = 1
) AS SOURCE
ON (TARGET.CID = SOURCE.CID AND TARGET.HIERARCHY_MODEL = ''Offering Tree (CID)'')

-- Update existing CID records - ONLY dimension fields, preserve assessment data
WHEN MATCHED THEN UPDATE SET
    TARGET.CID_NODE_NAME = SOURCE.CID_NODE_NAME,
    TARGET.CID_TREE_LEVEL = SOURCE.CID_TREE_LEVEL,
    TARGET.CID_PARENT_CID = SOURCE.CID_PARENT_CID,
    TARGET.CID_TREE_PATH = SOURCE.CID_TREE_PATH,
    TARGET.CID_DEPARTMENT = SOURCE.CID_DEPARTMENT,
    TARGET.CID_BUSINESS_UNIT = SOURCE.CID_BUSINESS_UNIT,
    TARGET."Division" = SOURCE.DIVISION_CODE,
    TARGET."Business Unit" = SOURCE.BA_CODE,
    TARGET."Product Line" = SOURCE.CID_PRODUCT_LINE,
    TARGET."Product Name" = SOURCE.CID_PRODUCT_DESC,
    TARGET."Product Line 1 Code" = SOURCE.CID_PL1_CODE,
    TARGET."Product Line 1 Description" = SOURCE.CID_PL1_DESC,
    TARGET."Product Line 2 Code" = SOURCE.CID_PL2_CODE,
    TARGET."Product Line 2 Description" = SOURCE.CID_PL2_DESC,
    TARGET."Product Line 3 Code" = SOURCE.CID_PL3_CODE,
    TARGET."Product Line 3 Description" = SOURCE.CID_PL3_DESC,
    TARGET.RELATED_GP_ID = SOURCE.RELATED_GP_ID,
    -- 8-level CID hierarchy
    TARGET.CID_Level_1 = SOURCE.CID_LEVEL_1,
    TARGET.CID_Level_2 = SOURCE.CID_LEVEL_2,
    TARGET.CID_Level_3 = SOURCE.CID_LEVEL_3,
    TARGET.CID_Level_4 = SOURCE.CID_LEVEL_4,
    TARGET.CID_Level_5 = SOURCE.CID_LEVEL_5,
    TARGET.CID_Level_6 = SOURCE.CID_LEVEL_6,
    TARGET.CID_Level_7 = SOURCE.CID_LEVEL_7,
    TARGET.CID_Level_8 = SOURCE.CID_LEVEL_8,
    -- Tracking fields
    TARGET.MODIFIED_BY = :DEFAULTUSERNAME,
    TARGET.LAST_MODIFIED = :SYSTIME,
    TARGET.MODIFICATION_TYPE = ''DIMENSION_SYNC'',
    TARGET."Is Deleted" = SOURCE."Is Deleted"

-- Insert new CID records with all fields from raw PERSISTENT_COMMON table
WHEN NOT MATCHED THEN
INSERT (
    HIERARCHY_MODEL, RELATED_GP_ID,
    CID, CID_NODE_NAME, CID_TREE_LEVEL, CID_PARENT_CID, CID_TREE_PATH,
    CID_DEPARTMENT, CID_BUSINESS_UNIT,
    "Division", "Business Unit", "Product Line", "Product Name",
    "Product Line 1 Code", "Product Line 1 Description",
    "Product Line 2 Code", "Product Line 2 Description",
    "Product Line 3 Code", "Product Line 3 Description",
    -- 8-level CID hierarchy
    CID_Level_1, CID_Level_2, CID_Level_3, CID_Level_4,
    CID_Level_5, CID_Level_6, CID_Level_7, CID_Level_8,
    "Is Deleted",

    -- Assessment fields with defaults
    ASSESSMENT_STATUS,
    ASSESSMENT_HIERARCHY_LEVEL,
    PARENT_ASSESSMENT_ID,
    INHERITANCE_DATE,
    ASSESSMENT_DATE,
    ASSESSED_BY,
    ASSESSMENT_NOTES,
    FLAG_REVIEW_NEEDED,
    AUDIT_STATUS,
    MODIFICATION_TYPE,
    MODIFIED_BY,
    LAST_MODIFIED,

    -- All detailed assessment fields (NULL for new CID records)
    "Recyclability_Specification",
    "DRR_Resource_Reduction_Specification",
    "Product_Total_Weight",
    "Certification_Scheme",
    "Product_Sustainable_Material_Biobased",
    "Product_Sustainable_Material_CertifiedLowEmission",
    "Product_Sustainable_Material_Chemical_Recycled",
    "Product_Sustainable_Material_Mechanical_Recycled",
    "Product_Sustainable_Material_PostConsumer",
    "Product_Sustainable_Material_PostIndustrial",
    "Site_Type",
    "Site_Location",
    "Waste_Treatment_Method",
    "UL_2799_Validation",
    "UL_Certificate_Number",
    "UL_Valid_Until",
    "Packaging_Total_Weight",
    "Packaging_Sustainable_Weight",
    "Packaging_Sustainable_Percentage",
    "Primary_Transport_Mode",
    "Main_Packaging_Supplier",
    "packaging_details",
    "Product_Efficiency_1",
    "Product_Efficiency_2",
    "Process_Efficiency_1",
    "Process_Efficiency_2",
    "Process_Efficiency_3",
    "Digital_Efficiency_1",
    "Product_Durability_1",
    "Product_Durability_2",
    "Product_Durability_3",
    "Product_Durability_4",
    "Product_Durability_5",
    "Lifetime_ExtensionServices_Offered",
    "Lifetime_ExtensionServices_RemoteMonitoring",
    "Lifetime_ExtensionServices_PredictiveMaintenance",
    "Lifetime_ExtensionServices_RepairServices",
    "Lifetime_ExtensionServices_SpareParts_Availability",
    "Lifetime_ExtensionServices_DigitalUpgrades",
    "Lifetime_ExtensionServices_Details",
    "Lifetime_ExtensionServices_Support8years",
    "Lifetime_ExtensionCustomer_Lifetime",
    "Lifetime_ExtensionCustomer_Support8years",
    "Takeback_Recycling",
    "Takeback_Refurbishment",
    "Takeback_Remanufacturing",
    "Takeback_Reuse",
    "Recycling_EoL_Instructions",
    "Recycling_DocID",
    "Recycling_DocID_Link",
    "Ecosolutions_DocID",
    "EPD_Document_ID",
    "LCA_Document_ID",
    "EPD_Link",
    "LCA_Link",
    APPROVAL_STATUS,

    -- Identifier tracking fields (added in V0.1.104)
    IDENTIFIER_SOURCE,
    IDENTIFIER_LEVEL,
    IDENTIFIER_VERIFIED_DATE,

    -- Temporary manual entry metadata (added in V0.1.105)
    TEMP_DIVISION,
    TEMP_BUSINESS_AREA,
    TEMP_PRODUCT_GROUP,

    "Product_Type",
    "Threshold_Exception",
    "Threshold_Exception_Rationale",
    "recyclability_details",
    "Existing_Product_Weight",
    "Redesigned_Product_Weight",
    "Design_Resource_Reduction_Rate",
    "Circular Design Principles Resource Reduction Threshold",
    "Lifetime_Document_ID",
    "Ecodesign_Document_ID"
)
VALUES (
    ''Offering Tree (CID)'',  -- HIERARCHY_MODEL value for CID records
    SOURCE.RELATED_GP_ID,     -- RELATED_GP_ID from raw table
    SOURCE.CID, SOURCE.CID_NODE_NAME, SOURCE.CID_TREE_LEVEL,
    SOURCE.CID_PARENT_CID, SOURCE.CID_TREE_PATH,
    SOURCE.CID_DEPARTMENT, SOURCE.CID_BUSINESS_UNIT,
    SOURCE.DIVISION_CODE, SOURCE.BA_CODE, SOURCE.CID_PRODUCT_LINE,
    SOURCE.CID_PRODUCT_DESC,
    SOURCE.CID_PL1_CODE, SOURCE.CID_PL1_DESC,
    SOURCE.CID_PL2_CODE, SOURCE.CID_PL2_DESC,
    SOURCE.CID_PL3_CODE, SOURCE.CID_PL3_DESC,
    -- 8-level CID hierarchy
    SOURCE.CID_LEVEL_1, SOURCE.CID_LEVEL_2, SOURCE.CID_LEVEL_3, SOURCE.CID_LEVEL_4,
    SOURCE.CID_LEVEL_5, SOURCE.CID_LEVEL_6, SOURCE.CID_LEVEL_7, SOURCE.CID_LEVEL_8,
    SOURCE."Is Deleted",

    -- Default values for assessment fields
    ''Not Started'',              -- ASSESSMENT_STATUS
    ''CID'',                      -- ASSESSMENT_HIERARCHY_LEVEL
    NULL,                         -- PARENT_ASSESSMENT_ID
    NULL,                         -- INHERITANCE_DATE
    :SYSTIME,                     -- ASSESSMENT_DATE
    :DEFAULTUSERNAME,             -- ASSESSED_BY
    NULL,                         -- ASSESSMENT_NOTES
    NULL,                         -- FLAG_REVIEW_NEEDED
    NULL,                         -- AUDIT_STATUS
    ''NEW_FROM_CID_DIMENSION'',   -- MODIFICATION_TYPE
    :DEFAULTUSERNAME,             -- MODIFIED_BY
    :SYSTIME,                     -- LAST_MODIFIED

    -- All detailed assessment fields (NULL for new CID records)
    NULL,  -- Recyclability_Specification
    NULL,  -- DRR_Resource_Reduction_Specification
    NULL,  -- Product_Total_Weight
    NULL,  -- Certification_Scheme
    NULL,  -- Product_Sustainable_Material_Biobased
    NULL,  -- Product_Sustainable_Material_CertifiedLowEmission
    NULL,  -- Product_Sustainable_Material_Chemical_Recycled
    NULL,  -- Product_Sustainable_Material_Mechanical_Recycled
    NULL,  -- Product_Sustainable_Material_PostConsumer
    NULL,  -- Product_Sustainable_Material_PostIndustrial
    NULL,  -- Site_Type
    NULL,  -- Site_Location
    NULL,  -- Waste_Treatment_Method
    NULL,  -- UL_2799_Validation
    NULL,  -- UL_Certificate_Number
    NULL,  -- UL_Valid_Until
    NULL,  -- Packaging_Total_Weight
    NULL,  -- Packaging_Sustainable_Weight
    NULL,  -- Packaging_Sustainable_Percentage
    NULL,  -- Primary_Transport_Mode
    NULL,  -- Main_Packaging_Supplier
    NULL,  -- packaging_details
    NULL,  -- Product_Efficiency_1
    NULL,  -- Product_Efficiency_2
    NULL,  -- Process_Efficiency_1
    NULL,  -- Process_Efficiency_2
    NULL,  -- Process_Efficiency_3
    NULL,  -- Digital_Efficiency_1
    NULL,  -- Product_Durability_1
    NULL,  -- Product_Durability_2
    NULL,  -- Product_Durability_3
    NULL,  -- Product_Durability_4
    NULL,  -- Product_Durability_5
    NULL,  -- Lifetime_ExtensionServices_Offered
    NULL,  -- Lifetime_ExtensionServices_RemoteMonitoring
    NULL,  -- Lifetime_ExtensionServices_PredictiveMaintenance
    NULL,  -- Lifetime_ExtensionServices_RepairServices
    NULL,  -- Lifetime_ExtensionServices_SpareParts_Availability
    NULL,  -- Lifetime_ExtensionServices_DigitalUpgrades
    NULL,  -- Lifetime_ExtensionServices_Details
    NULL,  -- Lifetime_ExtensionServices_Support8years
    NULL,  -- Lifetime_ExtensionCustomer_Lifetime
    NULL,  -- Lifetime_ExtensionCustomer_Support8years
    NULL,  -- Takeback_Recycling
    NULL,  -- Takeback_Refurbishment
    NULL,  -- Takeback_Remanufacturing
    NULL,  -- Takeback_Reuse
    NULL,  -- Recycling_EoL_Instructions
    NULL,  -- Recycling_DocID
    NULL,  -- Recycling_DocID_Link
    NULL,  -- Ecosolutions_DocID
    NULL,  -- EPD_Document_ID
    NULL,  -- LCA_Document_ID
    NULL,  -- EPD_Link
    NULL,  -- LCA_Link
    NULL,  -- APPROVAL_STATUS

    -- Identifier tracking fields (records from CID dimension are verified)
    ''VERIFIED'',                 -- IDENTIFIER_SOURCE (from dimension = verified)
    NULL,                         -- IDENTIFIER_LEVEL (not needed for dimension inserts)
    CURRENT_TIMESTAMP(),          -- IDENTIFIER_VERIFIED_DATE (verified at sync time)

    -- Temporary manual entry metadata (not used for dimension inserts)
    NULL,  -- TEMP_DIVISION (only used for manual entries)
    NULL,  -- TEMP_BUSINESS_AREA (only used for manual entries)
    NULL,  -- TEMP_PRODUCT_GROUP (only used for manual entries)

    -- New Design fields (all NULL for new records from dimension)
    NULL,  -- Product_Type
    NULL,  -- Threshold_Exception
    NULL,  -- Threshold_Exception_Rationale
    NULL,  -- recyclability_details
    NULL,  -- Existing_Product_Weight
    NULL,  -- Redesigned_Product_Weight
    NULL,  -- Design_Resource_Reduction_Rate
    NULL,  -- Circular Design Principles Resource Reduction Threshold
    NULL,  -- Lifetime_Document_ID
    NULL   -- Ecodesign_Document_ID
);

LET TEMP_MERGE_COUNT := CONCAT(''TEMP_MERGE_COUNT_'',TABLENAME);

CREATE OR REPLACE TEMPORARY TABLE identifier(:TEMP_MERGE_COUNT)
AS
SELECT :TABLENAME AS TABLE_NAME,"number of rows inserted" AS INSERTED_RECORD_COUNT,"number of rows updated" AS UPDATED_RECORD_COUNT
FROM TABLE(RESULT_SCAN(LAST_QUERY_ID()));

END
';