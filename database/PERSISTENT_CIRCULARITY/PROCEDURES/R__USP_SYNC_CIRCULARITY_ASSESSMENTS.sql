-- V0.0.23__CREATE_SYNC_PROCEDURE.sql
USE ROLE {{ sch_role_persistent_circularity }};

CREATE OR REPLACE PROCEDURE PERSISTENT_CIRCULARITY.USP_SYNC_CIRCULARITY_ASSESSMENTS("ACTIVITYLOGID" NUMBER(38,0), "TABLENAME" VARCHAR(16777216), "STOREDPROCNAME" VARCHAR(16777216))
RETURNS VARCHAR(16777216)
LANGUAGE SQL
EXECUTE AS CALLER
AS '


/*
---------------------------------------------------------------
OBJECT NAME: USP_SYNC_CIRCULARITY_ASSESSMENTS
---------------------------------------------------------------
CREATED BY: [Your Name]
CREATED DATE: [Current Date]
---------------------------------------------------------------
PURPOSE: Sync products from Dimension Product Line to
         Circularity Assessments preserving user assessments
         NOTE: This only syncs GPID records, CID records are managed separately
---------------------------------------------------------------
AFFECTED TABLES:
TARGET: PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
SOURCE: PERSISTENT_COMMON."Dimension Product Line"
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
    SOURCE_TABLE := ''Dimension Product Line'';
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

-- Mark only GPID records for deletion first (preserve CID records)
UPDATE PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
SET "Is Deleted" = TRUE
WHERE HIERARCHY_MODEL = ''Product Line (GPID)'';

MERGE INTO PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS AS TARGET
USING (
    SELECT     
        "Product SID",
        "GP ID",
        "ABB Global ID",
        "ABB Product ID",
        "Product Line",
        "Business Unit",
        "Division",
        "Product Group",
        "Product Line 1 Code",
        "Product Line 1 Description",
        "Product Line 2 Code",
        "Product Line 2 Description",
        "Product Line 3 Code",
        "Product Line 3 Description",
        "Circular Design Principles Applicability",
        "Circular Design Principles Recyclability Rate Threshold",
        "Circular Design Principles Recyclability Rate",
        "Circular Design Principles Resource Reduction Threshold",
        "Circular Design Principles Resource Reduction",
        "Circular Design Principles Lifetime",
        "Circular Design Principles Ecodesign",
        "Sustainable Material Content Applicability",
        "Sustainable Material Content Threshold",
        "Sustainable Material Content",
        "Group Waste to Landfill Target Applicability",
        "Group Waste to Landfill Target",
        "Sustainable Material Content in Packaging Applicability",
        "Sustainable Material Content in Packaging Threshold",
        "Sustainable Material Content in Packaging",
        "Improved Resource Efficiency for Customers Applicability",
        "Improved Resource Efficiency for Customers",
        "Offered With Extended Lifetime Applicability",
        "Offered with Extended Lifetime",
        "Offered With Takeback Services Applicability",
        "Offered with Takeback Services",
        "End of Life Instructions Applicability",
        "End of Life Instructions",
        "ABB EcoSolutions",
        "Life Cycle Assessment",
        "Environmental Product Declaration - EPD",
        "KPI11", "KPI12", "KPI13", "KPI14", "KPI_Applicable",
        "KPI1_Design", "KPI2_Sourcing", "KPI3_Wastetolandfill",
        "KPI4_PackagingandLogistics", "KPI5_Efficiency",
        "KPI6_Lifetime", "KPI7_Takeback", "KPI8_Recycling",
        "KPIs_fulfilled", "KPI_Ratio", "KPI_Missingtobefilled",
        "Product Frame Size",
        "Type Designation",
        "Saleable",
        "Sales Status",
        "Product Name",
        "Catalog Description",
        "Efficiency Level",
        "MDF Code",
        "ABB Type Designation",
        FALSE AS "Is Deleted"
    FROM PERSISTENT_COMMON."Dimension Product Line"
    WHERE "Is Deleted" != TRUE
) AS SOURCE
ON (TARGET."GP ID" = SOURCE."GP ID" AND TARGET.HIERARCHY_MODEL = ''Product Line (GPID)'')

-- Update existing records - ONLY dimension fields, preserve assessment data
WHEN MATCHED THEN UPDATE SET 
    TARGET."Product SID" = SOURCE."Product SID",
    TARGET."ABB Global ID" = SOURCE."ABB Global ID",
    TARGET."ABB Product ID" = SOURCE."ABB Product ID",
    TARGET."Product Line" = SOURCE."Product Line",
    TARGET."Business Unit" = SOURCE."Business Unit",
    TARGET."Division" = SOURCE."Division",
    TARGET."Product Group" = SOURCE."Product Group",
    TARGET."Product Line 1 Code" = SOURCE."Product Line 1 Code",
    TARGET."Product Line 1 Description" = SOURCE."Product Line 1 Description",
    TARGET."Product Line 2 Code" = SOURCE."Product Line 2 Code",
    TARGET."Product Line 2 Description" = SOURCE."Product Line 2 Description",
    TARGET."Product Line 3 Code" = SOURCE."Product Line 3 Code",
    TARGET."Product Line 3 Description" = SOURCE."Product Line 3 Description",
    TARGET."Product Frame Size" = SOURCE."Product Frame Size",
    TARGET."Type Designation" = SOURCE."Type Designation",
    TARGET."Saleable" = SOURCE."Saleable",
    TARGET."Sales Status" = SOURCE."Sales Status",
    TARGET."Product Name" = SOURCE."Product Name",
    TARGET."Catalog Description" = SOURCE."Catalog Description",
    TARGET."Efficiency Level" = SOURCE."Efficiency Level",
    TARGET."MDF Code" = SOURCE."MDF Code",
    TARGET."ABB Type Designation" = SOURCE."ABB Type Designation",
    -- Tracking fields
    TARGET.MODIFIED_BY = :DEFAULTUSERNAME,
    TARGET.LAST_MODIFIED = :SYSTIME,
    TARGET.MODIFICATION_TYPE = ''DIMENSION_SYNC'',
    TARGET."Is Deleted" = SOURCE."Is Deleted"
    
-- Insert new records with all fields from dimension
WHEN NOT MATCHED THEN
INSERT (
    HIERARCHY_MODEL, RELATED_GP_ID,  -- Add HIERARCHY_MODEL and RELATED_GP_ID fields
    "Product SID", 
    "GP ID", 
    "ABB Global ID", 
    "ABB Product ID",
    "Product Line", 
    "Business Unit", 
    "Division", 
    "Product Group",
    "Product Line 1 Code", 
    "Product Line 1 Description",
    "Product Line 2 Code", 
    "Product Line 2 Description",
    "Product Line 3 Code", 
    "Product Line 3 Description",
    "Circular Design Principles Applicability",
    "Circular Design Principles Recyclability Rate Threshold",
    "Circular Design Principles Recyclability Rate",
    "Circular Design Principles Resource Reduction Threshold",
    "Circular Design Principles Resource Reduction",
    "Circular Design Principles Lifetime",
    "Circular Design Principles Ecodesign",
    "Sustainable Material Content Applicability",
    "Sustainable Material Content Threshold",
    "Sustainable Material Content",
    "Group Waste to Landfill Target Applicability",
    "Group Waste to Landfill Target",
    "Sustainable Material Content in Packaging Applicability",
    "Sustainable Material Content in Packaging Threshold",
    "Sustainable Material Content in Packaging",
    "Improved Resource Efficiency for Customers Applicability",
    "Improved Resource Efficiency for Customers",
    "Offered With Extended Lifetime Applicability",
    "Offered with Extended Lifetime",
    "Offered With Takeback Services Applicability",
    "Offered with Takeback Services",
    "End of Life Instructions Applicability",
    "End of Life Instructions",
    "ABB EcoSolutions",
    "Life Cycle Assessment",
    "Environmental Product Declaration - EPD",
    "KPI11", "KPI12", "KPI13", "KPI14", "KPI_Applicable",
    "KPI1_Design", "KPI2_Sourcing", "KPI3_Wastetolandfill",
    "KPI4_PackagingandLogistics", "KPI5_Efficiency",
    "KPI6_Lifetime", "KPI7_Takeback", "KPI8_Recycling",
    "KPIs_fulfilled", "KPI_Ratio", "KPI_Missingtobefilled",
    "Product Frame Size", "Type Designation", "Saleable",
    "Sales Status", "Product Name", "Catalog Description",
    "Efficiency Level", "MDF Code", "ABB Type Designation",
    "Is Deleted",

        -- Additional assessment fields (not from dimension)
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
    "Waste_Sites_Details",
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

    -- New Design fields
    "Product_Type",
    "Threshold_Exception",
    "Threshold_Exception_Rationale",
    "recyclability_details",
    "Existing_Product_Weight",
    "Redesigned_Product_Weight",
    "Design_Resource_Reduction_Rate",
    "Lifetime_Document_ID",
    "Ecodesign_Document_ID"
)
VALUES (
    ''Product Line (GPID)'',  -- HIERARCHY_MODEL value for GPID records
    NULL,                     -- RELATED_GP_ID is NULL for GPID records
    SOURCE."Product SID", 
    SOURCE."GP ID", 
    SOURCE."ABB Global ID", 
    SOURCE."ABB Product ID",
    SOURCE."Product Line", 
    SOURCE."Business Unit", 
    SOURCE."Division", 
    SOURCE."Product Group",
    SOURCE."Product Line 1 Code", 
    SOURCE."Product Line 1 Description",
    SOURCE."Product Line 2 Code", 
    SOURCE."Product Line 2 Description",
    SOURCE."Product Line 3 Code", 
    SOURCE."Product Line 3 Description",
    SOURCE."Circular Design Principles Applicability",
    SOURCE."Circular Design Principles Recyclability Rate Threshold",
    SOURCE."Circular Design Principles Recyclability Rate",
    SOURCE."Circular Design Principles Resource Reduction Threshold",
    SOURCE."Circular Design Principles Resource Reduction",
    SOURCE."Circular Design Principles Lifetime",
    SOURCE."Circular Design Principles Ecodesign",
    SOURCE."Sustainable Material Content Applicability",
    SOURCE."Sustainable Material Content Threshold",
    SOURCE."Sustainable Material Content",
    SOURCE."Group Waste to Landfill Target Applicability",
    SOURCE."Group Waste to Landfill Target",
    SOURCE."Sustainable Material Content in Packaging Applicability",
    SOURCE."Sustainable Material Content in Packaging Threshold",
    SOURCE."Sustainable Material Content in Packaging",
    SOURCE."Improved Resource Efficiency for Customers Applicability",
    SOURCE."Improved Resource Efficiency for Customers",
    SOURCE."Offered With Extended Lifetime Applicability",
    SOURCE."Offered with Extended Lifetime",
    SOURCE."Offered With Takeback Services Applicability",
    SOURCE."Offered with Takeback Services",
    SOURCE."End of Life Instructions Applicability",
    SOURCE."End of Life Instructions",
    SOURCE."ABB EcoSolutions",
    SOURCE."Life Cycle Assessment",
    SOURCE."Environmental Product Declaration - EPD",
    SOURCE."KPI11", 
    SOURCE."KPI12", 
    SOURCE."KPI13", 
    SOURCE."KPI14", 
    SOURCE."KPI_Applicable",
    SOURCE."KPI1_Design", 
    SOURCE."KPI2_Sourcing", 
    SOURCE."KPI3_Wastetolandfill",
    SOURCE."KPI4_PackagingandLogistics", 
    SOURCE."KPI5_Efficiency",
    SOURCE."KPI6_Lifetime", 
    SOURCE."KPI7_Takeback", 
    SOURCE."KPI8_Recycling",
    SOURCE."KPIs_fulfilled", 
    SOURCE."KPI_Ratio", 
    SOURCE."KPI_Missingtobefilled",
    SOURCE."Product Frame Size", 
    SOURCE."Type Designation", 
    SOURCE."Saleable",
    SOURCE."Sales Status", 
    SOURCE."Product Name", 
    SOURCE."Catalog Description",
    SOURCE."Efficiency Level", 
    SOURCE."MDF Code", 
    SOURCE."ABB Type Designation",
    SOURCE."Is Deleted",
    
 -- Default values for assessment fields
    ''INHERITED_FROM_DIMENSION'',  -- ASSESSMENT_STATUS
    NULL,                          -- ASSESSMENT_HIERARCHY_LEVEL
    NULL,                          -- PARENT_ASSESSMENT_ID
    NULL,                          -- INHERITANCE_DATE
    :SYSTIME,                      -- ASSESSMENT_DATE
    :DEFAULTUSERNAME,              -- ASSESSED_BY
    NULL,                          -- ASSESSMENT_NOTES
    NULL,                          -- FLAG_REVIEW_NEEDED
    NULL,                          -- AUDIT_STATUS
    ''NEW_FROM_DIMENSION'',        -- MODIFICATION_TYPE
    :DEFAULTUSERNAME,              -- MODIFIED_BY
    :SYSTIME,                      -- LAST_MODIFIED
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
    NULL,  -- Waste_Sites_Details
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

    -- Identifier tracking fields (records from dimension are verified)
    ''VERIFIED'',           -- IDENTIFIER_SOURCE (from dimension = verified)
    NULL,                   -- IDENTIFIER_LEVEL (not needed for dimension inserts)
    CURRENT_TIMESTAMP(),    -- IDENTIFIER_VERIFIED_DATE (verified at sync time)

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