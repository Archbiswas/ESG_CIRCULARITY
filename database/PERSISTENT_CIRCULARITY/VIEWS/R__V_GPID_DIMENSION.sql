USE ROLE {{ sch_role_persistent_circularity }};

CREATE OR REPLACE VIEW PERSISTENT_CIRCULARITY.V_GPID_DIMENSION AS

SELECT
    "GP ID" AS GP_ID,
    "Product Group" AS PRODUCT_GROUP,
    "Product Line 1 Code" AS PL1_CODE,
    "Product Line 1 Description" AS PL1_DESC,
    "Product Line 2 Code" AS PL2_CODE,
    "Product Line 2 Description" AS PL2_DESC,
    "Product Line 3 Code" AS PL3_CODE,
    "Product Line 3 Description" AS PL3_DESC,
    "Product Line" AS PRODUCT_LINE,
    "Business Unit" AS BUSINESS_UNIT,
    "Division" AS DIVISION,
    LEFT("Division", 4) AS DIVISION_CODE,
    LEFT("Business Unit", 2) AS BA_CODE,
    "Product Name" AS PRODUCT_NAME



FROM PERSISTENT_COMMON."Dimension Product Line"

WHERE "Is Deleted" != TRUE;
