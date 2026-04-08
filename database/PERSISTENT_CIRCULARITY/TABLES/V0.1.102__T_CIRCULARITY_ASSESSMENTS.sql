USE ROLE {{ sch_role_persistent_circularity }};

DROP TABLE IF EXISTS PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS;

-- Recreate as regular table with new columns for 4-eye principle and additional input fields
-- Note: Existing data will be lost; consider backing up if needed
-- Modified to include both GPID and CID data using UNION approach
CREATE TABLE IF NOT EXISTS PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS AS
SELECT
    NULL::VARCHAR AS ASSESSMENT_STATUS,  -- 'Direct', 'Inherited', 'Not Assessed'
    NULL::VARCHAR AS ASSESSMENT_HIERARCHY_LEVEL,  -- Which level was actually assessed
    NULL::VARCHAR AS PARENT_ASSESSMENT_ID,  -- Reference to parent assessment
    NULL::TIMESTAMP_NTZ AS INHERITANCE_DATE, -- The 8 KPIs already exist in your table

    -- CID Support Columns
    'Product Line (GPID)'::VARCHAR(50) AS HIERARCHY_MODEL,  -- 'Product Line (GPID)' for GPID records
    NULL::VARCHAR(100) AS CID,
    NULL::VARCHAR(4000) AS CID_LIST,
    NULL::VARCHAR(500) AS CID_NODE_NAME,
    NULL::NUMBER(2) AS CID_TREE_LEVEL,
    NULL::VARCHAR(100) AS CID_PARENT_CID,
    NULL::VARCHAR(2000) AS CID_TREE_PATH,
    NULL::VARCHAR(100) AS CID_DEPARTMENT,
    NULL::VARCHAR(100) AS CID_BUSINESS_UNIT,

    -- 4-Eyes Confirmation Columns
    NULL::VARCHAR(255) AS CONFIRMED_BY,
    NULL::TIMESTAMP_NTZ AS CONFIRMED_AT,
    NULL::VARCHAR(1000) AS CONFIRM_COMMENT,

    -- Cross-hierarchy relationship
    NULL::VARCHAR AS RELATED_GP_ID,  -- For CID records, links to related GPID

    -- All columns from PERSISTENT_COMMON."Dimension Product Line"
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
    "Is Deleted",
    -- Tracking Info (New Columns)
    CURRENT_TIMESTAMP() AS ASSESSMENT_DATE,
    CURRENT_USER() AS ASSESSED_BY,
    NULL::VARCHAR AS ASSESSMENT_NOTES,
    NULL::BOOLEAN AS FLAG_REVIEW_NEEDED,
    NULL::VARCHAR AS AUDIT_STATUS,

    NULL::VARCHAR AS MODIFICATION_TYPE,
    NULL::VARCHAR AS MODIFIED_BY,
    NULL::TIMESTAMP_NTZ AS LAST_MODIFIED,

    -- Additional Input Fields from Assessment Template

    -- Design: Recyclability
    NULL::VARCHAR AS "Recyclability_Specification",

    -- Design: DRR (Design for reduced resource)
    NULL::VARCHAR AS "DRR_Resource_Reduction_Specification",

     -- Sourcing: Detailed sustainable content
    NULL::FLOAT AS "Product_Total_Weight",
    NULL::VARCHAR(200) AS "Certification_Scheme",
    NULL::FLOAT AS "Product_Sustainable_Material_Biobased",
    NULL::FLOAT AS "Product_Sustainable_Material_CertifiedLowEmission",
    NULL::FLOAT AS "Product_Sustainable_Material_Chemical_Recycled",
    NULL::FLOAT AS "Product_Sustainable_Material_Mechanical_Recycled",
    NULL::FLOAT AS "Product_Sustainable_Material_PostConsumer",
    NULL::FLOAT AS "Product_Sustainable_Material_PostIndustrial",

    -- Operations: Waste to Landfill
    NULL::VARCHAR(100) AS "Site_Type",
    NULL::VARCHAR(1000) AS "Site_Location",
    NULL::VARIANT AS "Waste_Sites_Details",  -- JSON field for detailed waste site information
    NULL::VARCHAR AS "Waste_Treatment_Method",
    NULL::VARCHAR AS "UL_2799_Validation",
    NULL::VARCHAR(200) AS "UL_Certificate_Number",
    NULL::DATE AS "UL_Valid_Until",

    -- Packaging & Logistics
    NULL::FLOAT AS "Packaging_Total_Weight",
    NULL::FLOAT AS "Packaging_Sustainable_Weight",
    NULL::FLOAT AS "Packaging_Sustainable_Percentage",
    NULL::VARCHAR(100) AS "Primary_Transport_Mode",
    NULL::VARCHAR(200) AS "Main_Packaging_Supplier",
    NULL::VARIANT AS "packaging_details",  -- JSON field for packaging components list

    -- Use Phase: Efficiency
    NULL::VARCHAR AS "Product_Efficiency_1",
    NULL::VARCHAR AS "Product_Efficiency_2",
    NULL::VARCHAR AS "Process_Efficiency_1",
    NULL::VARCHAR AS "Process_Efficiency_2",
    NULL::VARCHAR AS "Process_Efficiency_3",
    NULL::VARCHAR AS "Digital_Efficiency_1",

    -- Use Phase: Lifetime
    NULL::VARCHAR AS "Product_Durability_1",
    NULL::VARCHAR AS "Product_Durability_2",
    NULL::VARCHAR AS "Product_Durability_3",
    NULL::VARCHAR AS "Product_Durability_4",
    NULL::VARCHAR AS "Product_Durability_5",

    NULL::VARCHAR AS "Lifetime_ExtensionServices_Offered",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_RemoteMonitoring",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_PredictiveMaintenance",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_RepairServices",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_SpareParts_Availability",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_DigitalUpgrades",
    NULL::VARIANT AS "Lifetime_ExtensionServices_Details",  -- JSON field for selected lifetime extension services
    NULL::VARCHAR AS "Lifetime_ExtensionServices_Support8years",
    NULL::VARCHAR AS "Lifetime_ExtensionCustomer_Lifetime",
    NULL::VARCHAR AS "Lifetime_ExtensionCustomer_Support8years",

    -- End-of-Life: Takeback
    NULL::VARCHAR AS "Takeback_Recycling",
    NULL::VARCHAR AS "Takeback_Refurbishment",
    NULL::VARCHAR AS "Takeback_Remanufacturing",
    NULL::VARCHAR AS "Takeback_Reuse",

    -- End-of-Life: End-of-Life Instructions
    NULL::VARCHAR AS "Recycling_EoL_Instructions",
    NULL::VARCHAR AS "Recycling_DocID",
    NULL::VARCHAR AS "Recycling_DocID_Link",

    -- ABB EcoSolutions
    NULL::VARCHAR AS "Ecosolutions_DocID",

    -- Environmental Documentation
    NULL::VARCHAR AS "EPD_Document_ID",
    NULL::VARCHAR AS "LCA_Document_ID",
    NULL::VARCHAR AS "EPD_Link",
    NULL::VARCHAR AS "LCA_Link",

    -- Design: Additional fields for full design principles support
    NULL::VARCHAR(100) AS "Product_Type",
    NULL::BOOLEAN AS "Threshold_Exception",
    NULL::VARCHAR(2000) AS "Threshold_Exception_Rationale",
    NULL::VARIANT AS "recyclability_details",  -- JSON field for parts list
    NULL::FLOAT AS "Existing_Product_Weight",
    NULL::FLOAT AS "Redesigned_Product_Weight",
    NULL::FLOAT AS "Design_Resource_Reduction_Rate",
    NULL::VARCHAR(200) AS "Lifetime_Document_ID",
    NULL::VARCHAR(200) AS "Ecodesign_Document_ID",

    -- Audit

    NULL::VARCHAR AS APPROVAL_STATUS

FROM PERSISTENT_COMMON."Dimension Product Line"
WHERE "Is Deleted" = FALSE

UNION ALL

-- CID Data (from raw PERSISTENT_COMMON table)
SELECT
    'Not Started'::VARCHAR AS ASSESSMENT_STATUS,  -- Default status for CID assessments
    'CID'::VARCHAR AS ASSESSMENT_HIERARCHY_LEVEL,  -- CID level assessment
    NULL::VARCHAR AS PARENT_ASSESSMENT_ID,
    NULL::TIMESTAMP_NTZ AS INHERITANCE_DATE,

    -- CID Support Columns - populated directly from raw table
    'Offering Tree (CID)'::VARCHAR(50) AS HIERARCHY_MODEL,  -- 'Offering Tree (CID)' for CID records
    "C SID" AS CID,
    NULL::VARCHAR(4000) AS CID_LIST,  -- Not applicable for single CID
    "CID Node Name" AS CID_NODE_NAME,
    "CID Tree Level" AS CID_TREE_LEVEL,
    "CID Parent CID" AS CID_PARENT_CID,
    "CID Tree Path" AS CID_TREE_PATH,
    "CID Department" AS CID_DEPARTMENT,
    "CID Business Unit" AS CID_BUSINESS_UNIT,

    -- 4-Eyes Confirmation Columns
    NULL::VARCHAR(255) AS CONFIRMED_BY,
    NULL::TIMESTAMP_NTZ AS CONFIRMED_AT,
    NULL::VARCHAR(1000) AS CONFIRM_COMMENT,

    -- Cross-hierarchy relationship - populated for CID records
    "GP SID" AS RELATED_GP_ID,  -- Direct from raw table

    -- Map CID columns to match standard table columns (same order as GPID section)
    NULL::VARCHAR AS "Product SID",
    NULL::VARCHAR AS "GP ID",  -- GP ID stays NULL for CID records
    NULL::VARCHAR AS "ABB Global ID",
    NULL::VARCHAR AS "ABB Product ID",
    "CID Product Line" AS "Product Line",
    LEFT("CID Business Unit", 2) AS "Business Unit",  -- Extract BA code
    LEFT("CID Department", 4) AS "Division",  -- Extract Division code
    NULL::VARCHAR AS "Product Group",
    "CID Product Line 1 Code" AS "Product Line 1 Code",
    "CID Product Line 1 Desc" AS "Product Line 1 Description",
    "CID Product Line 2 Code" AS "Product Line 2 Code",
    "CID Product Line 2 Desc" AS "Product Line 2 Description",
    "CID Product Line 3 Code" AS "Product Line 3 Code",
    "CID Product Line 3 Desc" AS "Product Line 3 Description",
    -- KPI Applicability fields (all NULL for CID - no source data)
    NULL::VARCHAR AS "Circular Design Principles Applicability",
    NULL::VARCHAR AS "Circular Design Principles Recyclability Rate Threshold",
    NULL::VARCHAR AS "Circular Design Principles Recyclability Rate",
    NULL::VARCHAR AS "Circular Design Principles Resource Reduction Threshold",
    NULL::VARCHAR AS "Circular Design Principles Resource Reduction",
    NULL::VARCHAR AS "Circular Design Principles Lifetime",
    NULL::VARCHAR AS "Circular Design Principles Ecodesign",
    NULL::VARCHAR AS "Sustainable Material Content Applicability",
    NULL::VARCHAR AS "Sustainable Material Content Threshold",
    NULL::VARCHAR AS "Sustainable Material Content",
    NULL::VARCHAR AS "Group Waste to Landfill Target Applicability",
    NULL::VARCHAR AS "Group Waste to Landfill Target",
    NULL::VARCHAR AS "Sustainable Material Content in Packaging Applicability",
    NULL::VARCHAR AS "Sustainable Material Content in Packaging Threshold",
    NULL::VARCHAR AS "Sustainable Material Content in Packaging",
    NULL::VARCHAR AS "Improved Resource Efficiency for Customers Applicability",
    NULL::VARCHAR AS "Improved Resource Efficiency for Customers",
    NULL::VARCHAR AS "Offered With Extended Lifetime Applicability",
    NULL::VARCHAR AS "Offered with Extended Lifetime",
    NULL::VARCHAR AS "Offered With Takeback Services Applicability",
    NULL::VARCHAR AS "Offered with Takeback Services",
    NULL::VARCHAR AS "End of Life Instructions Applicability",
    NULL::VARCHAR AS "End of Life Instructions",
    NULL::VARCHAR AS "ABB EcoSolutions",
    NULL::VARCHAR AS "Life Cycle Assessment",
    NULL::VARCHAR AS "Environmental Product Declaration - EPD",
    -- KPI fields (all NULL for CID - no source data)
    NULL::VARCHAR AS "KPI11",
    NULL::VARCHAR AS "KPI12",
    NULL::VARCHAR AS "KPI13",
    NULL::VARCHAR AS "KPI14",
    NULL::VARCHAR AS "KPI_Applicable",
    NULL::VARCHAR AS "KPI1_Design",
    NULL::VARCHAR AS "KPI2_Sourcing",
    NULL::VARCHAR AS "KPI3_Wastetolandfill",
    NULL::VARCHAR AS "KPI4_PackagingandLogistics",
    NULL::VARCHAR AS "KPI5_Efficiency",
    NULL::VARCHAR AS "KPI6_Lifetime",
    NULL::VARCHAR AS "KPI7_Takeback",
    NULL::VARCHAR AS "KPI8_Recycling",
    NULL::VARCHAR AS "KPIs_fulfilled",
    NULL::VARCHAR AS "KPI_Ratio",
    NULL::VARCHAR AS "KPI_Missingtobefilled",
    -- Product dimension fields
    NULL::VARCHAR AS "Product Frame Size",
    NULL::VARCHAR AS "Type Designation",
    NULL::VARCHAR AS "Saleable",
    NULL::VARCHAR AS "Sales Status",
    "CID Product Desc" AS "Product Name",
    NULL::VARCHAR AS "Catalog Description",
    NULL::VARCHAR AS "Efficiency Level",
    NULL::VARCHAR AS "MDF Code",
    NULL::VARCHAR AS "ABB Type Designation",
    FALSE AS "Is Deleted",

    -- Tracking Info (New Columns)
    CURRENT_TIMESTAMP() AS ASSESSMENT_DATE,
    'SYSTEM_CID_IMPORT'::VARCHAR AS ASSESSED_BY,
    NULL::VARCHAR AS ASSESSMENT_NOTES,
    NULL::BOOLEAN AS FLAG_REVIEW_NEEDED,
    NULL::VARCHAR AS AUDIT_STATUS,

    NULL::VARCHAR AS MODIFICATION_TYPE,
    NULL::VARCHAR AS MODIFIED_BY,
    NULL::TIMESTAMP_NTZ AS LAST_MODIFIED,

    -- Additional Input Fields from Assessment Template (all NULL for CID entries initially)
    NULL::VARCHAR AS "Recyclability_Specification",
    NULL::VARCHAR AS "DRR_Resource_Reduction_Specification",
    NULL::FLOAT AS "Product_Total_Weight",
    NULL::VARCHAR(200) AS "Certification_Scheme",
    NULL::FLOAT AS "Product_Sustainable_Material_Biobased",
    NULL::FLOAT AS "Product_Sustainable_Material_CertifiedLowEmission",
    NULL::FLOAT AS "Product_Sustainable_Material_Chemical_Recycled",
    NULL::FLOAT AS "Product_Sustainable_Material_Mechanical_Recycled",
    NULL::FLOAT AS "Product_Sustainable_Material_PostConsumer",
    NULL::FLOAT AS "Product_Sustainable_Material_PostIndustrial",
    NULL::VARCHAR(100) AS "Site_Type",
    NULL::VARCHAR(1000) AS "Site_Location",
    NULL::VARIANT AS "Waste_Sites_Details",  -- JSON field for detailed waste site information
    NULL::VARCHAR AS "Waste_Treatment_Method",
    NULL::VARCHAR AS "UL_2799_Validation",
    NULL::VARCHAR(200) AS "UL_Certificate_Number",
    NULL::DATE AS "UL_Valid_Until",
    NULL::FLOAT AS "Packaging_Total_Weight",
    NULL::FLOAT AS "Packaging_Sustainable_Weight",
    NULL::FLOAT AS "Packaging_Sustainable_Percentage",
    NULL::VARCHAR(100) AS "Primary_Transport_Mode",
    NULL::VARCHAR(200) AS "Main_Packaging_Supplier",
    NULL::VARIANT AS "packaging_details",
    NULL::VARCHAR AS "Product_Efficiency_1",
    NULL::VARCHAR AS "Product_Efficiency_2",
    NULL::VARCHAR AS "Process_Efficiency_1",
    NULL::VARCHAR AS "Process_Efficiency_2",
    NULL::VARCHAR AS "Process_Efficiency_3",
    NULL::VARCHAR AS "Digital_Efficiency_1",
    NULL::VARCHAR AS "Product_Durability_1",
    NULL::VARCHAR AS "Product_Durability_2",
    NULL::VARCHAR AS "Product_Durability_3",
    NULL::VARCHAR AS "Product_Durability_4",
    NULL::VARCHAR AS "Product_Durability_5",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_Offered",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_RemoteMonitoring",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_PredictiveMaintenance",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_RepairServices",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_SpareParts_Availability",
    NULL::VARCHAR AS "Lifetime_ExtensionServices_DigitalUpgrades",
    NULL::VARIANT AS "Lifetime_ExtensionServices_Details",  -- JSON field for selected lifetime extension services
    NULL::VARCHAR AS "Lifetime_ExtensionServices_Support8years",
    NULL::VARCHAR AS "Lifetime_ExtensionCustomer_Lifetime",
    NULL::VARCHAR AS "Lifetime_ExtensionCustomer_Support8years",
    NULL::VARCHAR AS "Takeback_Recycling",
    NULL::VARCHAR AS "Takeback_Refurbishment",
    NULL::VARCHAR AS "Takeback_Remanufacturing",
    NULL::VARCHAR AS "Takeback_Reuse",
    NULL::VARCHAR AS "Recycling_EoL_Instructions",
    NULL::VARCHAR AS "Recycling_DocID",
    NULL::VARCHAR AS "Recycling_DocID_Link",
    NULL::VARCHAR AS "Ecosolutions_DocID",
    NULL::VARCHAR AS "EPD_Document_ID",
    NULL::VARCHAR AS "LCA_Document_ID",
    NULL::VARCHAR AS "EPD_Link",
    NULL::VARCHAR AS "LCA_Link",
    NULL::VARCHAR(100) AS "Product_Type",
    NULL::BOOLEAN AS "Threshold_Exception",
    NULL::VARCHAR(2000) AS "Threshold_Exception_Rationale",
    NULL::VARIANT AS "recyclability_details",
    NULL::FLOAT AS "Existing_Product_Weight",
    NULL::FLOAT AS "Redesigned_Product_Weight",
    NULL::FLOAT AS "Design_Resource_Reduction_Rate",
    NULL::VARCHAR(200) AS "Lifetime_Document_ID",
    NULL::VARCHAR(200) AS "Ecodesign_Document_ID",
    NULL::VARCHAR AS APPROVAL_STATUS

FROM PERSISTENT_COMMON."Dimension Product Line GPID CID"
WHERE "Source System" = 'MD_ABBPRODUCTS'
    AND "C SID" IS NOT NULL
    AND "C SID" != '';  -- Only CID records (exclude GPID-only records) 