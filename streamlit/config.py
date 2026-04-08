# Database Configuration
DATABASE_TABLES = {
    "assessments": "PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS",
    "assessments_rls": "PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS",
    "gpid_dimension": "PERSISTENT_CIRCULARITY.V_GPID_DIMENSION",
    "cid_dimension": "PERSISTENT_CIRCULARITY.V_CID_DIMENSION",
    "change_log": "PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG",
    "audit": "PERSISTENT_CIRCULARITY.T_CIRCULARITY_AUDIT",
    "abb_sites_waste": "PERSISTENT_CIRCULARITY.T_ABB_SITES_WASTE_TO_LANDFILL"
}

# Timezone Configuration
# Timestamps in database are stored as UTC, convert to this timezone for display
# Common timezones: 'Europe/Zurich', 'Asia/Tokyo', 'Asia/Seoul', 'America/New_York'
# Full list: https://en.wikipedia.org/wiki/List_of_tz_database_time_zones
DISPLAY_TIMEZONE = 'Europe/Zurich'  # UTC+1 (CET) / UTC+2 (CEST)

# Admins who can modify settings (FALLBACK only - database table is authoritative)
# This list is used ONLY if T_CIRCULARITY_SYSTEM_ADMINS table doesn't exist or is empty
# To add/remove admins, use the Admin tab > Manage Admins in the application
SYSTEM_ADMINS = [
    "fabian.schwab@ch.abb.com"]


def get_system_admins_from_db(session):
    """
    Get active system administrators from database.
    Falls back to config.py SYSTEM_ADMINS if table doesn't exist or is empty.

    Args:
        session: Snowflake session object

    Returns:
        list: List of admin email addresses (lowercase)
    """
    try:
        result = session.sql("""
            SELECT ADMIN_EMAIL
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_SYSTEM_ADMINS
            WHERE IS_ACTIVE = TRUE
        """).collect()

        if result:
            db_admins = [row['ADMIN_EMAIL'].lower() for row in result]
            return db_admins
        else:
            # Table exists but empty - fall back to config
            return [admin.lower() for admin in SYSTEM_ADMINS]

    except Exception:
        # Table doesn't exist or query failed - fall back to config
        return [admin.lower() for admin in SYSTEM_ADMINS]


def is_current_user_admin() -> bool:
    """
    Check if current user is a system administrator.
    Uses cached value from session state if available (set in streamlit_app.py).
    Falls back to checking database if not cached.

    Returns:
        bool: True if user is admin, False otherwise
    """
    import streamlit as st

    # Return cached value if available (set in streamlit_app.py)
    if 'is_admin' in st.session_state:
        return st.session_state.is_admin

    # Fallback: Calculate if not cached
    username = st.session_state.get('username', '').lower()
    if 'data_service' in st.session_state:
        admins = get_system_admins_from_db(st.session_state.data_service.session)
    else:
        admins = [admin.lower() for admin in SYSTEM_ADMINS]

    is_admin = username in admins
    st.session_state.is_admin = is_admin  # Cache for next time
    return is_admin


def is_effective_admin():
    """
    Check if current user should see admin features and debug output.
    Respects Admin Test Mode - when viewing as Validator or Regular User,
    returns False even for actual admins.

    Returns:
        bool: True if user should see admin features, False otherwise
    """
    import streamlit as st

    # Use the new helper function
    is_real_admin = is_current_user_admin()

    if not is_real_admin:
        return False

    # If admin, check test mode override
    # effective_is_admin is set in streamlit_app.py based on admin test mode
    return st.session_state.get('effective_is_admin', is_real_admin)

# DEPRECATED: Change validators for 4-eye principle
# Validators are now managed via database table: PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
# This list is kept for reference only and is no longer used by the application
# To add/remove validators, use the Admin tab in the application
CHANGE_VALIDATORS = [
    "fabian.schwab@ch.abb.com",
    "rohini.ramachandran@in.abb.com",
    "juhana.kainulainen@ch.abb.com",
]

# Debug mode settings (only accessible to SYSTEM_ADMINS)
DEBUG_MODE_ENABLED = True  # Set to False for PROD, True for TEST/DEV
DEBUG_MODE_DEFAULT = False  # Default state when user logs in


# GPID Hierarchy Levels (renamed for consistency with CID_HIERARCHY_LEVELS)
GPID_HIERARCHY_LEVELS = {
    "Product Group": {"db_column": "Product_Group"},
    "Product Line 1": {"db_column": "Product_Line_1"},
    "Product Line 2": {"db_column": "Product_Line_2"},
    "Product Line 3": {"db_column": "Product_Line_3"},
    "GP ID": {"db_column": "GP ID"}
}

# CID Configuration (Offering Tree) - 8-level hierarchy structure
# Each CID can occupy any level from 1 (root) to 8 (leaf)
# CID_TREE_LEVEL indicates which level this specific CID is at
CID_TREE_LEVELS = {
    1: "Business Area",
    2: "Division",
    3: "Product Group",
    4: "Product Family",
    5: "Product Line",
    6: "Product",
    7: "Sub-Product",
    8: "Component"
}

CID_ASSESSMENT_LEVELS = [5, 6, 7, 8]  # Most assessments at levels 5-8 (lower levels)

# CID Hierarchy Levels for Assessment (8 levels from root to leaf)
# Each level stores the full path from root (Level 1) to this CID
# Example: If CID is at Level 4, columns CID_LEVEL_1 through CID_LEVEL_4 will be populated
CID_HIERARCHY_LEVELS = [
    "CID Level 1",  # Top level (e.g., Business Area)
    "CID Level 2",  # Second level (e.g., Division)
    "CID Level 3",  # Third level (e.g., Product Group)
    "CID Level 4",  # Fourth level (e.g., Product Family)
    "CID Level 5",  # Fifth level (e.g., Product Line)
    "CID Level 6",  # Sixth level (e.g., Product)
    "CID Level 7",  # Seventh level (e.g., Sub-Product)
    "CID Level 8"   # Eighth level (e.g., Component)
]

# CID Database Column Mappings (for V_CID_DIMENSION view and T_CIRCULARITY_ASSESSMENTS)
# NOTE: Column names are uppercase because Snowflake uppercases unquoted identifiers
CID_COLUMN_MAPPINGS = {
    "identifier": {
        "CID Level 1": 'CID_LEVEL_1',  # CID Node 1 from dimension
        "CID Level 2": 'CID_LEVEL_2',  # CID Node 2 from dimension
        "CID Level 3": 'CID_LEVEL_3',  # CID Node 3 from dimension
        "CID Level 4": 'CID_LEVEL_4',  # CID Node 4 from dimension
        "CID Level 5": 'CID_LEVEL_5',  # CID Node 5 from dimension
        "CID Level 6": 'CID_LEVEL_6',  # CID Node 6 from dimension
        "CID Level 7": 'CID_LEVEL_7',  # CID Node 7 from dimension
        "CID Level 8": 'CID_LEVEL_8'   # CID Node 8 from dimension
    },
    "description": {
        "CID Level 1": 'CID_LEVEL_1_NAME',  # CID Node Name 1 from dimension
        "CID Level 2": 'CID_LEVEL_2_NAME',  # CID Node Name 2 from dimension
        "CID Level 3": 'CID_LEVEL_3_NAME',  # CID Node Name 3 from dimension
        "CID Level 4": 'CID_LEVEL_4_NAME',  # CID Node Name 4 from dimension
        "CID Level 5": 'CID_LEVEL_5_NAME',  # CID Node Name 5 from dimension
        "CID Level 6": 'CID_LEVEL_6_NAME',  # CID Node Name 6 from dimension
        "CID Level 7": 'CID_LEVEL_7_NAME',  # CID Node Name 7 from dimension
        "CID Level 8": 'CID_LEVEL_8_NAME'   # CID Node Name 8 from dimension
    },
    "tree_level": 'CID_TREE_LEVEL'  # Indicates which level (1-8) this CID is at
}


# Recycling rate mapping based on part type and material (Updated from RR_Snowflake.xlsx)
RECYCLING_RATES = {
    "Parts_which_require_selective_treatment": {
        "Cable (high current)": 33,
        "Cable (low current)": 24,
        "Battery (lead-acid)": 60,
        "Battery (Ni-Cd) (2 type: portable (<1 kg); non-portable (>1 kg))": 70,
        "Other battery": 45,
        "PWB (printed wiring board with components): Poor": 14,
        "PWB (printed wiring board with components): Intermediate": 17,
        "PWB (printed wiring board with components): Rich": 18,
        "CRT (cathode ray tube)": 90,
        "LCD (liquid crystal display)": 0,
        "Electrolyte capacitors": 0
    },
    "Parts_with_a_single_recyclable_material": {
        "ABS (acrylonitrile butadiene styrene)": 94,
        "ABS with any additives": 94,
        "PP (polypropylene)": 94,
        "PP+EPDM": 94,
        "PP-GF (polypropylene + glass fibre)": 94,
        "PP with natural fibres (e.g. hemp)": 0,
        "PP with any other additives": 94,
        "HIPS (high impact polystyrene)": 94,
        "HIPS with any additives": 94,
        "GPPS (general purpose polystyrene)": 98,
        "PE (polyethylene copolymer)": 94,
        "SAN (styrene acrylonitrile) with and without additives": 94,
        "PC (polycarbonate) with and without additives": 94,
        "ABS-PC with and without additives": 94,
        "PA (polyamide) with and without additives": 94,
        "PA-6 with and without additives": 94,
        "EP (EPOXY resin)": 0,
        "PF (phenol formaldehyde resin)": 0,
        "PUR (polyurethane foam)": 0,
        "Other polymers": 0,
        "Steel (general)": 95,
        "Stainless steel (magnetic)": 95,
        "Stainless steel (non-magnetic)": 95,
        "Aluminum": 95,
        "Copper": 95,
        "Nickel pure": 95,
        "Zinc die casting": 95,
        "Magnesium": 95,
        "Other metal": 95,
        "Glass (door panel)": 0,
        "Glass (shelf)": 0
    },
    "Parts_which_go_to_separation_process": {
        "ABS": 74,
        "ABS (GF: glass fibre-reinforced)": 0,
        "PA (polyamide)": 70,
        "PA6  (GF: glass fibre-reinforced)": 0,
        "PC (polycarbonate)": 70,
        "PC/ABS": 70,
        "PC-G (glass reinforced)": 0,
        "PVC": 0,
        "HDPE with or without additive (high density polyethylene)": 0,
        "PP (polypropylene)": 90,
        "PP+EPDM (ethylene propylene diene monomer)": 90,
        "PP-GF (glass fibre)": 90,
        "PP with any other additives": 0,
        "P/E": 90,
        "EP (epoxy resin)": 0,
        "PF (phenol formaldehyde resin)": 0,
        "PUR(polyurethane foam)": 0,
        "HIPS": 83,
        "HIPS with any additive": 0,
        "SAN with or without additive": 0,
        "Other polymer with our without any additives": 0,
        "Steel (general)": 94,
        "Stainless steel (non-magnetic)": 60,
        "Aluminum": 91,
        "Copper": 85,
        "Other metal": 70
    }
}

PART_TYPES = [
    "Parts_which_require_selective_treatment",
    "Parts_with_a_single_recyclable_material", 
    "Parts_which_go_to_separation_process"
]

# Dynamic materials list - will be populated based on part type selection
MATERIALS = []  # This will be dynamically populated

FIELD_MAPPING = [
    ("AssessmentType", "REVENUE", "G14"),  # Revenue for coverage tracking by business impact
    ("AssessmentType", "Environmental Product Declaration - EPD", "I19"),
    ("AssessmentType", "EPD_Document_ID", "G19"),
    ("AssessmentType", "EPD_Link", "K19"),
    ("AssessmentType", "Life Cycle Assessment", "I21"),
    ("AssessmentType", "LCA_Document_ID", "G21"),
    
    ("Design", "Circular Design Principles Recyclability Rate", "C20"),
    ("Design", "Circular Design Principles Recyclability Rate Threshold", "C18"),
    ("Design", "Product_Type", "C16"),
    ("Design", "Threshold_Exception", "C17"),
    ("Design", "Threshold_Exception_Rationale", "C19"),
    ("Design", "recyclability_details", "C21"),
    ("Design", "Recyclability_Specification", "C22"),
    ("Design", "Existing_Product_Weight", "C30"),
    ("Design", "Redesigned_Product_Weight", "C32"),
    ("Design", "Design_Resource_Reduction_Rate", "C34"),
    ("Design", "Circular Design Principles Resource Reduction Threshold", "C35"),
    ("Design", "Circular Design Principles Resource Reduction", "C41"),
    ("Design", "DRR_Resource_Reduction_Specification", "C43"),
    ("Design", "Lifetime_Document_ID", "C53"),
    ("Design", "Circular Design Principles Lifetime", "C55"),
    ("Design", "Ecodesign_Document_ID", "C62"),
    ("Design", "LCA_Link", "D65"),


    ("Sourcing", "Sustainable Material Content Threshold", "F27"),
    ("Sourcing", "Product_Total_Weight", "D29"),
    ("Sourcing", "Certification_Scheme", "D30"),
    ("Sourcing", "Product_Sustainable_Material_Mechanical_Recycled", "D31"),
    ("Sourcing", "Product_Sustainable_Material_Chemical_Recycled", "D33"),
    ("Sourcing", "Product_Sustainable_Material_Biobased", "D35"),
    ("Sourcing", "Product_Sustainable_Material_PostIndustrial", "D37"),
    ("Sourcing", "Product_Sustainable_Material_CertifiedLowEmission", "D39"),
    ("Sourcing", "Product_Sustainable_Material_PostConsumer", "D41"),
    # ("Sourcing", "Sourcing_Show_On_Website", "A50"),  # Product website disclosure - Commented out: columns don't exist in table yet
    # ("Sourcing", "Sourcing_Documentation_Links", "A51"),  # Documentation references - Commented out: columns don't exist in table yet

    ("WasteLandfill", "Waste_Treatment_Method", "D19"),
    ("WasteLandfill", "UL_2799_Validation", "D21"),
    
    ("PackagingLogistics", "Sustainable Material Content in Packaging Threshold", "C32"),
    ("PackagingLogistics", "Primary_Transport_Mode", "H55"),
    ("PackagingLogistics", "Main_Packaging_Supplier", "H56"),
    ("PackagingLogistics", "Packaging_Total_Weight", "H58"),
    ("PackagingLogistics", "Packaging_Sustainable_Percentage", "K58"),  # K58 is the percentage, not weight
    ("PackagingLogistics", "packaging_details", "H61"), 
    
    ("Efficiency", "Product_Efficiency_1", "I15"),
    ("Efficiency", "Product_Efficiency_2", "I17"),
    ("Efficiency", "Process_Efficiency_1", "I23"),
    ("Efficiency", "Process_Efficiency_2", "I25"),
    ("Efficiency", "Process_Efficiency_3", "I27"),
    ("Efficiency", "Digital_Efficiency_1", "I34"),
    
    ("Lifetime", "Product_Durability_1", "I20"),
    ("Lifetime", "Product_Durability_2", "I22"),
    ("Lifetime", "Product_Durability_3", "I24"),
    ("Lifetime", "Product_Durability_4", "I26"),
    ("Lifetime", "Product_Durability_5", "I28"),
    ("Lifetime", "Lifetime_ExtensionServices_Offered", "I34"),
    ("Lifetime", "Lifetime_ExtensionServices_RemoteMonitoring", "M34"),
    ("Lifetime", "Lifetime_ExtensionServices_PredictiveMaintenance", "M36"),
    ("Lifetime", "Lifetime_ExtensionServices_RepairServices", "M38"),
    ("Lifetime", "Lifetime_ExtensionServices_SpareParts_Availability", "M40"),
    ("Lifetime", "Lifetime_ExtensionServices_DigitalUpgrades", "M42"),
    ("Lifetime", "Lifetime_ExtensionServices_Support8years", "I44"),
    ("Lifetime", "Lifetime_ExtensionCustomer_Lifetime", "I50"),
    ("Lifetime", "Lifetime_ExtensionCustomer_Support8years", "I52"),
    ("Lifetime", "Lifetime_Comments", "N2"),  # Comments column for documentation

    ("Takeback", "Takeback_Recycling", "D21"),
    ("Takeback", "Takeback_Refurbishment", "D23"),
    ("Takeback", "Takeback_Remanufacturing", "D25"),
    ("Takeback", "Takeback_Reuse", "D27"),
    
    ("Recycling", "Recycling_EoL_Instructions", "E12"),
    ("Recycling", "Recycling_DocID", "D14"),
    ("Recycling", "Recycling_DocID_Link", "C16"),

    ("EcoSolutions", "ABB EcoSolutions", "F8"),
    ("Design", "Ecosolutions_DocID", "C65"),
    
]

SUSTAINABLE_MATERIAL_THRESHOLD = 25.0  # Fixed per EU Taxonomy - no exceptions

# Add a comment or documentation string
"""
SUSTAINABLE_MATERIAL_THRESHOLD is fixed at 25% based on EU Taxonomy on Circularity requirements.
This threshold applies to all Business Areas with no possibility for exceptions.
Reference: EU Taxonomy Regulation on Circular Economy
"""
SUSTAINABLE_MATERIAL_CATEGORIES = {
    "Polymers (plastics)": [
        "Mechanically Recycled Polymer",
        "Chemically Recycled Polymer",
        "Biobased (renewable) Polymer"
    ],
    "Metals": [
        "Post-industrial recycled metals",
        "Certified low-emission metals",
        "Post-consumer recycled metals"
    ]
}


RECYCLABILITY_RATE_THRESHOLD = 80.0  # Default threshold in % per ABB Circularity Wiki (July 2025)
# Exception: 40% threshold for EL Business Area due to high share of thermoset plastics and electronics

PACKAGING_SUSTAINABILITY_THRESHOLD = 65.0  # Fixed per EU Taxonomy - no exceptions

# Add documentation
"""
PACKAGING_SUSTAINABILITY_THRESHOLD is fixed at 65% based on EU Taxonomy requirements.
This threshold applies to all Business Areas with no possibility for exceptions.
Reference: EU Taxonomy Regulation - Circular Economy criteria
"""


# Packaging field mappings
PACKAGING_FIELD_MAPPINGS = {
    "total_weight": "Packaging_Total_Weight",
    "sustainable_percentage": "Packaging_Sustainable_Percentage",  # K58 contains the percentage directly
    "details": "packaging_details",
    "primary_transport": "Primary_Transport_Mode",
    "main_supplier": "Main_Packaging_Supplier"
}

# Efficiency KPI definitions
EFFICIENCY_CRITERIA = {
    "Product Efficiency": [
        {
            "id": "product_eff_1",
            "question": "Can the product be considered energy-efficient against comparable product on the market or older products from the same line?",
            "field": "Product_Efficiency_1"
        },
        {
            "id": "product_eff_2", 
            "question": "Does the product require less energy to operate compared to comparable product on the market or older products from the same line?",
            "field": "Product_Efficiency_2"
        }
    ],
    "Process Efficiency": [
        {
            "id": "process_eff_1",
            "question": "Can the product contribute to improving/optimizing processes at customers'?",
            "field": "Process_Efficiency_1"
        },
        {
            "id": "process_eff_2",
            "question": "Can the product contribute to making customer's operations more resilient and reliable?",
            "field": "Process_Efficiency_2"
        },
        {
            "id": "process_eff_3",
            "question": "Does the product contribute to reducing customer operations' environmental footprint by reducing energy consumption, water consumption, waste generation?",
            "field": "Process_Efficiency_3"
        }
    ],
    "Digital Efficiency": [
        {
            "id": "digital_eff_1",
            "question": "Can the product be digitally-supported to optimize usage and eventually optimize customer asset?",
            "field": "Digital_Efficiency_1"
        }
    ]
}

# Lifetime KPI definitions
LIFETIME_CRITERIA = {
    "Product Durability & Upgradability": [
        {
            "id": "durability_1",
            "question": "Is the product's lifetime extended beyond its original expected lifetime, thanks to services, maintenance and repairs, modularity?",
            "field": "Product_Durability_1",
            "mandatory": False
        },
        {
            "id": "durability_2",
            "question": "Are the key spare parts for the product available for at least 8 years after placing the last unit of the model on the market?",
            "field": "Product_Durability_2",
            "mandatory": True  # This is mandatory
        },
        {
            "id": "durability_3",
            "question": "Does modular design support and extend the product/asset lifetime?",
            "field": "Product_Durability_3",
            "mandatory": False
        },
        {
            "id": "durability_4",
            "question": "Can the product be upgraded and become more efficient thanks to changes in hardware or digitalization?",
            "field": "Product_Durability_4",
            "mandatory": False
        },
        {
            "id": "durability_5",
            "question": "Are hardware components, software support and software/firmware, including updates, available to the customer for at least 8 years?",
            "field": "Product_Durability_5",
            "mandatory": True  # This is mandatory
        }
    ],
    "Lifetime Extension Services": [
        {
            "id": "extension_services",
            "question": "Are lifetime extension services offered to customers?",
            "field": "Lifetime_ExtensionServices_Offered",
            "mandatory": False
        },
        {
            "id": "extension_8years",
            "question": "Are the key spare parts for the product available for at least 8 years after placing the last unit of the model on the market?",
            "field": "Lifetime_ExtensionServices_Support8years",  # Fixed: Match LIFETIME_FIELD_MAPPINGS
            "mandatory": True  # This is mandatory
        }
    ],
    "Customer Asset Lifetime": [
        {
            "id": "asset_lifetime",
            "question": "Does the product/solution contribute to increasing the lifetime of the asset in a sustainable way?",
            "field": "Lifetime_ExtensionCustomer_Lifetime",  # Fixed: Match LIFETIME_FIELD_MAPPINGS
            "mandatory": False
        },
        {
            "id": "asset_8years",
            "question": "Are hardware components, software support and software/firmware, including updates, available to customer for at least 8 years?",
            "field": "Lifetime_ExtensionCustomer_Support8years",  # Fixed: Match LIFETIME_FIELD_MAPPINGS
            "mandatory": True  # This is mandatory
        }
    ]
}

LIFETIME_EXTENSION_SERVICES = [
    "Remote monitoring",
    "Predictive maintenance",
    "Repair services",
    "Spare-parts availability",
    "Digital upgrades"
]

# Database field mapping for Lifetime Extension Services
LIFETIME_EXTENSION_SERVICE_FIELDS = {
    "Remote monitoring": "Lifetime_ExtensionServices_RemoteMonitoring",
    "Predictive maintenance": "Lifetime_ExtensionServices_PredictiveMaintenance",
    "Repair services": "Lifetime_ExtensionServices_RepairServices",
    "Spare-parts availability": "Lifetime_ExtensionServices_SpareParts_Availability",
    "Digital upgrades": "Lifetime_ExtensionServices_DigitalUpgrades"
}

# Lifetime tab field mappings
LIFETIME_FIELD_MAPPINGS = {
    # Extension Services
    "services_offered": "Lifetime_ExtensionServices_Offered",
    "services_8years": "Lifetime_ExtensionServices_Support8years",

    # Customer Asset Lifetime
    "customer_lifetime": "Lifetime_ExtensionCustomer_Lifetime",
    "customer_8years": "Lifetime_ExtensionCustomer_Support8years",

    # Product Durability fields
    "durability_1": "Product_Durability_1",
    "durability_2": "Product_Durability_2",
    "durability_3": "Product_Durability_3",
    "durability_4": "Product_Durability_4",
    "durability_5": "Product_Durability_5"
}

# Takeback service definitions
TAKEBACK_SERVICES = {
    "Takeback_Recycling": {
        "name": "Take-back for Recycling",
        "definition": "Process by which a used product is disassembled and reduced to its raw materials so they can be used to produce new products.",
        "field": "Takeback_Recycling"
    },
    "Takeback_Refurbishment": {
        "name": "Take-back for Refurbishment",
        "definition": "Providing a cleaned and repaired product in full working order. Unlike a field repair or upgrade, refurbishment is performed in a factory with operational specifications and does not seek to increase the product's original manufactured capability.",
        "field": "Takeback_Refurbishment"
    },
    "Takeback_Remanufacturing": {
        "name": "Take-back for Remanufacturing",
        "definition": "More complex than refurbishment, detailed and comprehensive disassembly and reassembly process that brings a used product back to at least its specified state as original equipment. New features and upgrades can be added so that the product share the latest technology that is available with current production models and can be sold on an 'as-new' basis.",
        "field": "Takeback_Remanufacturing"
    },
    "Takeback_Reuse": {
        "name": "Take-back for Reuse",
        "definition": "Putting a product or a component to same or a different use, after it has fulfilled its original function.",
        "field": "Takeback_Reuse"
    }
}

# Recycling/End-of-Life definitions
CRITICAL_RAW_MATERIALS = [
    "Copper", "Tungsten", "Cobalt", "Nickel - battery grade",
    "Magnesium metal", "Platinum group metals (iridium, palladium, platinum, rhodium, ruthenium)",
    "Manganese - battery grade", "Natural graphite - battery grade", "Germanium",
    "Boron - metallurgy grade", "Rare earth elements for magnets (neodymium, praseodymium, terbium, dysprosium, gadolinium, samarium, cerium)",
    "Titanium metal", "Bismuth", "Gallium", "Lithium - battery grade", "Silicon metal"
]

EOL_INSTRUCTIONS_REQUIREMENTS = {
    "mandatory": [
        "Recycling or disposal instructions",
        "Mentions of hazardous substances and safe disposal methods",
        "Presence and weight of critical raw materials"
    ],
    "recommended": [
        "Explosion diagram",
        "Dismantling instructions", 
        "Weight of main recyclable materials"
    ]
}

# ABB EcoSolutions definitions
ECOSOLUTIONS_INFO = {
    "description": "ABB EcoSolutions is a self-designed product tool (logo + QR code) targeted towards customers, providing full transparency on the circularity value and environmental impact of ABB products.",
    "benefits": [
        "Provides transparency on circularity value",
        "Shows environmental impact metrics",
        "Customer-facing certification",
        "QR code for easy access",
        "Enhances product sustainability profile",
        "Supports customer sustainability goals"
    ]
}

# Design tab thresholds and definitions
DESIGN_PRINCIPLES = {
    "recyclability": {
        "name": "Design for closing resource loops",
        "threshold": 80.0,  # Default per Wiki July 2025 - 40% exception for EL BA
        "mandatory": True,
        "description": "The product is designed and maintained with the target of reaching a high recyclability rate at end-of-life to preserve resources and close loops.",
        "exception_threshold": 40.0,  # For EL Business Area (thermoset plastics/electronics)
        "exception_bas": ["EL"]  # Business Areas eligible for 40% exception
    },
    "resource_reduction": {
        "name": "Design for reduced resource consumption", 
        "threshold": 10.0,  # FIXED - No exceptions
        "mandatory": False,
        "fixed_threshold": True,  # Add this flag
        "description": "The product is designed and maintained with the target of using minimum resource input. Fixed 10% threshold for all Business Areas."
    },
    "long_lifetime": {
        "name": "Design for long lifetime",
        "mandatory": False,
        "description": "The product is designed and maintained for extending its lifetime."
    },
    "system_change": {
        "name": "Design for system change",
        "mandatory": False,
        "description": "The product or solution is designed and maintained with the aim of lowering environmental impact by considering the entire value chain."
    }
}

SUSTAINABLE_MATERIALS_DEFINITIONS = {
    "Polymers (plastics)": {
        "Mechanically Recycled Polymer": {
            "field": "Product_Sustainable_Material_Mechanical_Recycled",
            "description": "Obtained from recovered post-consumer plastic waste through mechanical processes. Mass-balance certification should be avoided.",
            "unit": "kg"
        },
        "Chemically Recycled Polymer": {
            "field": "Product_Sustainable_Material_Chemical_Recycled", 
            "description": "Obtained from recovered post-consumer plastic waste through chemical processes (i.e., depolymerization into monomers using solvents or conversion of plastic waste into pyrolysis oil). Mass-balance certification, like ISCC, can be accepted.",
            "unit": "kg"
        },
        "Biobased (renewable) Polymer": {
            "field": "Product_Sustainable_Material_Biobased",
            "description": "Obtained from sustainably-grown, renewable feedstock. Agricultural/forest-based bio-waste acceptable if waste materials not suitable for human/animal consumption. Must comply with EU Directive 2018/2001. Forest-based must be FSC/PEFC certified. Must be recyclable with lower carbon footprint than fossil alternative. Mass-balance certification (ISCC) accepted.",
            "unit": "kg"
        }
    },
    "Metals": {
        "Post-industrial recycled metals": {
            "field": "Product_Sustainable_Material_PostIndustrial",
            "description": "Material diverted from waste stream during manufacturing. Excludes material reclaimed within same process that generated it (e.g., remelting/regrinding).",
            "unit": "kg"
        },
        "Post-consumer recycled metals": {
            "field": "Product_Sustainable_Material_PostConsumer",
            "description": "Material generated by households or industry as end users which can no longer be used for intended purpose.",
            "unit": "kg"
        },
        "Certified low-emission metals": {
            "field": "Product_Sustainable_Material_CertifiedLowEmission",
            "description": "Metals generated using low-emission processes (e.g., green hydrogen, renewable energy). Renewable energy certificates alone not accepted. Mass-balance certification accepted.",
            "unit": "kg"
        }
    }
}
# Sustainable packaging types
SUSTAINABLE_PACKAGING_TYPES = [
    "Not sustainable",
    "Biobased Polymer",
    "Chemically Recycled Polymer",
    "FSC 100% Cardboard",
    "FSC 100% Chipboard",
    "FSC 100% Paper",
    "FSC 100% Paperboard",
    "FSC 100% Wood",
    "FSC Mix Cardboard",
    "FSC Mix Chipboard",
    "FSC Mix Paper",
    "FSC Mix Paperboard",
    "FSC Mix Wood",
    "FSC Recycled Cardboard",
    "FSC Recycled Chipboard",
    "FSC Recycled Paper",
    "FSC Recycled Wood",
    "Low Emission Metals",
    "Mechanically Recycled Polymer",
    "Program for the Endorsement of Forest Certification (PEFC)",
    "Recycled Cardboard",
    "Recycled Chipboard",
    "Recycled Foil",
    "Recycled Metal",
    "Recycled Paper",
    "Recycled Paperboard",
    "Recycled Wood",
    "Reusable"
]

# Helper function to determine if a type is automatically 100% sustainable
def is_fully_sustainable(sustainable_type: str) -> bool:
    """Check if a sustainable type is automatically 100% sustainable"""
    return "FSC 100%" in sustainable_type


CERTIFICATION_SCHEMES = [
    "ISCC (International Sustainability & Carbon Certification)",
    "FSC (Forest Stewardship Council)",
    "PEFC (Programme for Endorsement of Forest Certification)",
    "Third-party assurance",
    "Supplier declaration (last resort)"
]

# Waste to Landfill definitions
WASTE_TO_LANDFILL_OPTIONS = {
    "no_waste": "No non-hazardous waste is sent to a landfill",
    "waste_no_alternative": "Non-hazardous waste is sent to a landfill, where there is no alternative option available within 100km of a facility",
    "waste_with_alternative": "Non-hazardous waste is sent to a landfill, where there IS an alternative option available within 100km of a facility"
}

WASTE_EXCLUSIONS = [
    "Real estate construction activities (concrete, soil)",
    "Hazardous waste (covered separately)",
    "Third-party operated facilities on site"
]

WASTE_INCLUSIONS = [
    "Manufacturing waste",
    "Office waste", 
    "Canteen waste (if operated by ABB)",
    "Warehouse waste",
    "All non-hazardous solid waste from ABB operations"
]

SUSTAINABLE_PACKAGING_CATEGORIES = {
    "Polymers (plastics)": {
        "Reusable": "Designed for reuse in closed/open-loop system with multiple rotations (e.g., reusable plastic box returned to ABB)",
        "Mechanically recycled": "From recovered post-consumer plastic waste through mechanical processes. Mass-balance certification avoided.",
        "Chemically recycled": "From recovered post-consumer plastic waste through chemical processes. Mass-balance (ISCC) accepted.",
        "Bio-based": "From sustainably-grown renewable feedstock. Must be FSC/PEFC certified if forest-based. Must be recyclable with lower carbon footprint than fossil alternative."
    },
    "Paper/Cardboard/Wood": {
        "Reusable": "Designed for reuse system with multiple rotations (e.g., EUR standardized wood pallets)",
        "Mechanically recycled": "From recovered post-consumer/post-industrial waste (e.g., recycled cardboard)",
        "FSC 100%": "100% from FSC-certified forests",
        "FSC Recycled": "From recycled materials, FSC-certified or controlled forests",
        "FSC Mix": "From recycled materials, FSC-certified or controlled forests",
        "PEFC Certified": "Program for Endorsement of Forest Certification with Chain of Custody"
    },
    "Metals": {
        "Reusable": "Designed for reuse system with multiple rotations (e.g., metal pallets)",
        "Recycled metals": "Secondary metals containing recycled content",
        "Low-emission metals": "Generated using renewable energy or low-emission processes"
    }
}

PACKAGING_MATERIALS = [
    "Cardboard",
    "Corrugated cardboard",
    "Paper",
    "Paperboard",
    "Chipboard",
    "Crinkle paper",
    "Shredded paper",
    "Corrugated bubble paper",
    "Honeycomb sleeves",
    "Molded pulp",
    "Wood",
    "Wood pallets",
    "Plywood",
    "Plastic (PP)",
    "Plastic (PE)",
    "Plastic (PET)",
    "Plastic (PS)",
    "Plastic (PVC)",
    "Plastic (Other)",
    "Steel",
    "Metal strapping",
    "Metal containers",
    "Aluminum",
    "Other"
]

TRANSPORT_MODES = [
    "Road transportation (primary)",
    "Sea transportation",
    "Air transportation",
    "Rail transportation",
    "Multimodal"
]

# ===============================================================================
# CENTRALIZED KPI DEFINITIONS
# ===============================================================================
# All KPI definitions, calculations, and mappings in one place
# Consolidates logic from assessment_service.py, excel_service.py and other files

# KPI database field names (used in SQL queries and data operations)
KPI_FIELD_NAMES = {
    "kpi1": "KPI1_Design",
    "kpi2": "KPI2_Sourcing",
    "kpi3": "KPI3_Wastetolandfill",
    "kpi4": "KPI4_PackagingandLogistics",
    "kpi5": "KPI5_Efficiency",
    "kpi6": "KPI6_Lifetime",
    "kpi7": "KPI7_Takeback",
    "kpi8": "KPI8_Recycling",
    "kpis_fulfilled": "KPIs_fulfilled",
    "kpi_ratio": "KPI_Ratio",
    "kpi_missing": "KPI_Missingtobefilled"
}

# Assessment summary field names
ASSESSMENT_FIELD_NAMES = {
    "identifier": "IDENTIFIER",
    "division": "Division",
    "gp_id": "GP ID",
    "product_group": "Product Group",
    "product_line_1": "Product Line 1",
    "product_line_2": "Product Line 2",
    "product_line_3": "Product Line 3",
    "recyclability_rate": "Circular Design Principles Recyclability Rate",
    "lca": "Life Cycle Assessment",
    "epd": "Environmental Product Declaration - EPD",
    "ecosolutions": "ABB EcoSolutions"
}

KPI_DEFINITIONS = {
    "KPI1_Design": {
        "name": "Design for closing resource loops",
        "category": "Design",
        "description": "Product meets recyclability rate threshold to close resource loops",
        "type": "threshold",
        "database_fields": {
            "primary": "Circular Design Principles Recyclability Rate",
            "threshold": "Circular Design Principles Recyclability Rate Threshold",
            "result": "KPI1_Design"
        },
        "excel_mapping": {
            "value": ("Design", "C20"),
            "threshold": ("Design", "C18")
        },
        "calculation": {
            "method": "threshold_comparison",
            "default_threshold": 80.0,  # Per ABB Circularity Wiki July 2025
            "exception_threshold": 40.0,  # For EL Business Area
            "unit": "percentage",
            "pass_criteria": "value >= threshold"
        },
        "ui_fields": [
            "Circular Design Principles Recyclability Rate",
            "Circular Design Principles Recyclability Rate Threshold",
            "Recyclability_Specification"
        ],
        "weight": 1.0,
        "mandatory": True
    },

    "KPI2_Sourcing": {
        "name": "Sustainable material content",
        "category": "Sourcing",
        "description": "Percentage of sustainable materials in product",
        "type": "calculated",
        "database_fields": {
            "weight": "Product_Total_Weight",
            "materials": [
                "Product_Sustainable_Material_Mechanical_Recycled",
                "Product_Sustainable_Material_Chemical_Recycled",
                "Product_Sustainable_Material_Biobased",
                "Product_Sustainable_Material_PostIndustrial",
                "Product_Sustainable_Material_CertifiedLowEmission",
                "Product_Sustainable_Material_PostConsumer"
            ],
            "result": "KPI2_Sourcing"
        },
        "excel_mapping": {
            "total_weight": ("Sourcing", "D29"),
            "mech_recycled": ("Sourcing", "D31"),
            "chem_recycled": ("Sourcing", "D33"),
            "biobased": ("Sourcing", "D35"),
            "post_industrial": ("Sourcing", "D37"),
            "certified_low_emission": ("Sourcing", "D39"),
            "post_consumer": ("Sourcing", "D41"),
            "value": ("Sourcing", "F43")  # Pre-calculated KPI result from Excel
        },
        "calculation": {
            "method": "percentage_of_total",
            "formula": "sum(sustainable_materials) / total_weight * 100",
            "threshold": 25.0,
            "unit": "percentage",
            "pass_criteria": "percentage >= threshold"
        },
        "ui_fields": [
            "Product_Total_Weight",
            "Product_Sustainable_Material_Biobased",
            "Product_Sustainable_Material_CertifiedLowEmission",
            "Product_Sustainable_Material_Chemical_Recycled",
            "Product_Sustainable_Material_Mechanical_Recycled",
            "Product_Sustainable_Material_PostConsumer",
            "Product_Sustainable_Material_PostIndustrial"
        ],
        "weight": 1.0,
        "mandatory": True
    },

    "KPI3_Wastetolandfill": {
        "name": "Zero waste to landfill",
        "category": "Waste to Landfill",
        "description": "No non-hazardous waste sent to landfill",
        "type": "check",
        "database_fields": {
            "primary": "Waste_Treatment_Method",
            "result": "KPI3_Wastetolandfill"
        },
        "excel_mapping": {
            "value": ("WasteLandfill", "D19")
        },
        "calculation": {
            "method": "exact_match",
            "expected_values": [
                # KPI MET: No waste to landfill
                "No non-hazardous waste is sent to a landfill",
                "NoNoHaWaSeLa",  # Abbreviated form
                # KPI MET: Waste to landfill but NO alternative within 100km
                "Non-hazardous waste is sent to a landfill, where there is no alternative option available within 100km of a facility",
                "NoHaWaSeLaAlDiMeEx"  # Abbreviated form
            ],
            "rejected_values": [
                # KPI NOT MET: Waste to landfill WITH alternative within 100km
                "Non-hazardous waste is sent to a landfill, where there IS an alternative option available within 100km of a facility"
            ],
            "pass_criteria": "value in expected_values"
        },
        "ui_fields": [
            "Waste_Treatment_Method",
            "UL_2799_Validation"
        ],
        "weight": 1.0,
        "mandatory": True
    },

    "KPI4_PackagingandLogistics": {
        "name": "Sustainable packaging content",
        "category": "Packaging & Logistics",
        "description": "Percentage of sustainable packaging materials",
        "type": "calculated",
        "database_fields": {
            "total_weight": "Packaging_Total_Weight",
            "percentage": "Packaging_Sustainable_Percentage",
            "result": "KPI4_PackagingandLogistics"
        },
        "excel_mapping": {
            "total_weight": ("PackagingLogistics", "H58"),
            "percentage": ("PackagingLogistics", "K58")  # K58 contains the percentage directly
        },
        "calculation": {
            "method": "compare_percentage",
            "formula": "percentage from K58 compared to threshold",
            "threshold": 65.0,
            "unit": "percentage",
            "pass_criteria": "percentage >= threshold"
        },
        "ui_fields": [
            "Packaging_Total_Weight",
            "Packaging_Sustainable_Percentage"
        ],
        "weight": 1.0,
        "mandatory": True
    },

    "KPI5_Efficiency": {
        "name": "Improved resource efficiency for customers",
        "category": "Efficiency",
        "description": "At least one efficiency improvement must be offered (Product, Process, or Digital)",
        "type": "any_check",
        "database_fields": {
            "primary": "Product_Efficiency_1",
            "result": "KPI5_Efficiency"
        },
        "excel_mapping": {
            "product_eff_1": ("Efficiency", "I15"),
            "product_eff_2": ("Efficiency", "I17"),
            "process_eff_1": ("Efficiency", "I23"),
            "process_eff_2": ("Efficiency", "I25"),
            "process_eff_3": ("Efficiency", "I27"),
            "digital_eff_1": ("Efficiency", "I34")
        },
        "calculation": {
            "method": "any_field_check",
            "fields": [
                "Product_Efficiency_1",
                "Product_Efficiency_2",
                "Process_Efficiency_1",
                "Process_Efficiency_2",
                "Process_Efficiency_3",
                "Digital_Efficiency_1"
            ],
            "expected_values": ["Y", "Yes", True],
            "pass_criteria": "at_least_one_field_has_yes"
        },
        "ui_fields": [
            "Product_Efficiency_1",
            "Product_Efficiency_2",
            "Process_Efficiency_1",
            "Process_Efficiency_2",
            "Process_Efficiency_3",
            "Digital_Efficiency_1"
        ],
        "weight": 1.0,
        "mandatory": False
    },

    "KPI6_Lifetime": {
        "name": "Extended lifetime services",
        "category": "Lifetime",
        "description": "At least one of three categories must be fulfilled: Product durability, Lifetime extension services, or Customer asset lifetime extension",
        "type": "category_check",
        "database_fields": {
            "primary": "Product_Durability_1",
            "result": "KPI6_Lifetime"
        },
        "excel_mapping": {
            "category1_durability": [("Lifetime", "I20"), ("Lifetime", "I22"), ("Lifetime", "I24"), ("Lifetime", "I26"), ("Lifetime", "I28")],
            "category2_services": [("Lifetime", "I34"), ("Lifetime", "I44")],
            "category3_customer": [("Lifetime", "I50"), ("Lifetime", "I52")]
        },
        "calculation": {
            "method": "category_or_check",
            "categories": {
                "Product durability & upgradability": {
                    "fields": ["Product_Durability_1", "Product_Durability_2", "Product_Durability_3", "Product_Durability_4", "Product_Durability_5"],
                    "requirement": "at_least_one_yes"
                },
                "Lifetime extension services offered": {
                    "fields": ["Lifetime_ExtensionServices_Offered", "Lifetime_ExtensionServices_Support8years"],
                    "requirement": "at_least_one_yes"
                },
                "Lifetime extension of customer assets": {
                    "fields": ["Lifetime_ExtensionCustomer_Lifetime", "Lifetime_ExtensionCustomer_Support8years"],
                    "requirement": "at_least_one_yes"
                }
            },
            "pass_criteria": "at_least_one_category_fulfilled"
        },
        "ui_fields": [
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
            "Lifetime_ExtensionServices_Support8years",
            "Lifetime_ExtensionCustomer_Lifetime",
            "Lifetime_ExtensionCustomer_Support8years"
        ],
        "weight": 1.0,
        "mandatory": False
    },

    "KPI7_Takeback": {
        "name": "Takeback services offered",
        "category": "Takeback",
        "description": "At least one takeback service must be offered (Recycling, Refurbishment, Remanufacturing, or Reuse)",
        "type": "any_check",
        "database_fields": {
            "primary": "Takeback_Recycling",
            "result": "KPI7_Takeback"
        },
        "excel_mapping": {
            "recycling": ("Takeback", "D21"),
            "refurbishment": ("Takeback", "D23"),
            "remanufacturing": ("Takeback", "D25"),
            "reuse": ("Takeback", "D27")
        },
        "calculation": {
            "method": "any_field_check",
            "fields": [
                "Takeback_Recycling",
                "Takeback_Refurbishment",
                "Takeback_Remanufacturing",
                "Takeback_Reuse"
            ],
            "expected_values": ["Y", "Yes", True],
            "pass_criteria": "at_least_one_field_has_yes"
        },
        "ui_fields": [
            "Takeback_Recycling",
            "Takeback_Refurbishment",
            "Takeback_Remanufacturing",
            "Takeback_Reuse"
        ],
        "weight": 1.0,
        "mandatory": False
    },

    "KPI8_Recycling": {
        "name": "End-of-life instructions provided",
        "category": "Recycling",
        "description": "Product includes end-of-life recycling instructions with document ID (link optional)",
        "type": "multi_check",
        "database_fields": {
            "primary": "Recycling_EoL_Instructions",
            "secondary": "Recycling_DocID",
            "tertiary": "Recycling_DocID_Link",
            "result": "KPI8_Recycling"
        },
        "excel_mapping": {
            "instructions": ("Recycling", "E12"),
            "doc_id": ("Recycling", "D14"),
            "doc_link": ("Recycling", "C16")
        },
        "calculation": {
            "method": "multi_field_check",
            "required_fields": {
                "Recycling_EoL_Instructions": ["Y", "Yes", True],
                "Recycling_DocID": "not_empty"
            },
            "optional_fields": {
                "Recycling_DocID_Link": "not_empty"
            },
            "pass_criteria": "Recycling_EoL_Instructions='Yes' AND Recycling_DocID is not empty (link optional)"
        },
        "ui_fields": [
            "Recycling_EoL_Instructions",
            "Recycling_DocID",
            "Recycling_DocID_Link"
        ],
        "weight": 1.0,
        "mandatory": False
    }
}

# KPI Categories mapping for backward compatibility
KPI_CATEGORIES = {
    "Design": ["KPI1_Design"],
    "Sourcing": ["KPI2_Sourcing"],
    "Waste to Landfill": ["KPI3_Wastetolandfill"],
    "Packaging & Logistics": ["KPI4_PackagingandLogistics"],
    "Efficiency": ["KPI5_Efficiency"],
    "Lifetime": ["KPI6_Lifetime"],
    "Takeback": ["KPI7_Takeback"],
    "Recycling": ["KPI8_Recycling"]
}

# Summary KPIs
KPI_SUMMARY_FIELDS = [
    "KPIs_fulfilled",      # Total count of KPIs that are met
    "KPI_Ratio",          # Ratio of fulfilled KPIs (0.0 to 1.0)
    "KPI_Missingtobefilled" # Count of KPIs not yet met
]

# Assessment status definitions
ASSESSMENT_STATUS_OPTIONS = [
    "Not Started",
    "In Progress",
    "Draft",
    "Pending Review",
    "Under Review",
    "Approved",
    "Published",
    "Archived"
]

# Product type classification (NEW MAY 2025 - for passive products)
PRODUCT_TYPE_CLASSIFICATION = {
    "Active": {
        "description": "Products with electronics, software, firmware requiring regular updates",
        "examples": ["Drives", "Motors with digital interface", "Control systems", "PLCs"],
        "kpi6_requirement": "8-year spare parts AND software/firmware support mandatory"
    },
    "Passive": {
        "description": "Products without active electronics/software, mechanical/electrical only",
        "examples": ["Cables", "Mechanical components", "Passive electrical components"],
        "kpi6_requirement": "Can use 'Design for long lifetime' criteria instead of 8-year requirement"
    }
}

# Helper functions for KPI calculations
def get_kpi_by_category(category: str) -> list:
    """Get all KPIs for a specific category"""
    return [kpi_id for kpi_id, config in KPI_DEFINITIONS.items()
            if config.get('category') == category]

def get_mandatory_kpis() -> list:
    """Get list of mandatory KPI IDs"""
    return [kpi_id for kpi_id, config in KPI_DEFINITIONS.items()
            if config.get('mandatory', False)]





def get_kpi_thresholds() -> dict:
    """Get mapping of KPI IDs to their thresholds"""
    thresholds = {}
    for kpi_id, config in KPI_DEFINITIONS.items():
        calc = config.get('calculation', {})
        if 'threshold' in calc:
            thresholds[kpi_id] = calc['threshold']
        elif 'default_threshold' in calc:
            thresholds[kpi_id] = calc['default_threshold']
    return thresholds