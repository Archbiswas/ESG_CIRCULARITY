"""
Unified Data Service for both GPID and CID hierarchies
Core data operations and database interactions
"""

import pandas as pd
import streamlit as st
from typing import Dict, Any, List, Optional, Tuple
import json
from datetime import datetime
from snowflake.snowpark.context import get_active_session
from SERVICES.logging_service import logger


def normalize_value(v):
    """Normalize values, treating NaN/None/empty as NULL"""
    import math

    if v is None:
        return None
    if isinstance(v, str):
        # Check for empty, "Not Set", and string "NaN"
        stripped = v.strip()
        if stripped == "" or stripped == "Not Set" or stripped.upper() == "NAN":
            return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if pd.isna(v):
        return None
    return v


class DataService:
    def __init__(self):
        """Initialize data service"""
        self._session = None

        from config import DATABASE_TABLES
        self.table_name = DATABASE_TABLES["assessments"]
        self.rls_view = DATABASE_TABLES["assessments_rls"]
        self.gpid_dimension_view = DATABASE_TABLES["gpid_dimension"]
        self.cid_dimension_view = DATABASE_TABLES["cid_dimension"]
        self.audit_table = DATABASE_TABLES["audit"]
        self.change_log_table = DATABASE_TABLES["change_log"]
        
        # GPID hierarchy mapping (for assessments table)
        self.gpid_hierarchy = {
            "Product Group": '"Product Group"',
            "Product Line 1": '"Product Line 1 Code"',
            "Product Line 2": '"Product Line 2 Code"',
            "Product Line 3": '"Product Line 3 Code"',
            "GP ID": '"GP ID"'
        }

        # GPID dimension view mapping (for validation against dimension table)
        self.gpid_dimension_hierarchy = {
            "Product Group": 'PRODUCT_GROUP',
            "Product Line 1": 'PL1_CODE',
            "Product Line 2": 'PL2_CODE',
            "Product Line 3": 'PL3_CODE',
            "GP ID": 'GP_ID'
        }

        self.gpid_descriptions = {
            "Product Group": '"Product Group"',
            "Product Line 1": '"Product Line 1 Description"',
            "Product Line 2": '"Product Line 2 Description"',
            "Product Line 3": '"Product Line 3 Description"',
            "GP ID": '"Product Name"'
        }

        # GPID dimension description mapping
        self.gpid_dimension_descriptions = {
            "Product Group": 'PRODUCT_GROUP',
            "Product Line 1": 'PL1_DESC',
            "Product Line 2": 'PL2_DESC',
            "Product Line 3": 'PL3_DESC',
            "GP ID": 'PRODUCT_NAME'
        }
        
        # CID hierarchy mapping - use config instead of hardcoded values
        from config import CID_COLUMN_MAPPINGS
        self.cid_hierarchy = CID_COLUMN_MAPPINGS["identifier"].copy()
        # Add CID column mapping for inheritance (unique identifier column)
        self.cid_hierarchy["CID"] = "CID"
        self.cid_descriptions = CID_COLUMN_MAPPINGS["description"]
    
    @property
    def session(self):
        """Get Snowflake session"""
        if self._session is None:
            self._session = get_active_session()
        return self._session

    def is_user_admin(self, user_email: str = None) -> bool:
        """Check if current user is a system administrator"""
        try:
            from config import get_system_admins_from_db, SYSTEM_ADMINS
            if user_email is None:
                user_email = st.session_state.get('username', '')
            admins = get_system_admins_from_db(self.session)
            return user_email.lower() in admins
        except ImportError:
            return False

    # ============ UNIFIED VALIDATION ============
    
    def validate_identifiers(self, identifiers: List[str],
                           hierarchy_model: str = "Product Line (GPID)",
                           level: str = None) -> Dict[str, Any]:
        """Validate identifiers against database"""
        if not identifiers:
            return {'valid': [], 'invalid': [], 'details': []}

        # Clean and deduplicate
        identifiers = [str(i).strip() for i in identifiers]
        identifiers = list(set(identifiers))

        if hierarchy_model == "Offering Tree (CID)":
            return self._validate_cids(identifiers)
        else:
            return self._validate_gpids(identifiers, level or "GP ID")

    def validate_identifiers_flexible(self, identifiers: List[str],
                                     hierarchy_model: str = "Product Line (GPID)",
                                     level: str = None) -> Dict[str, Any]:
        """
        Validate identifiers with separation of verified vs unverified
        This method is used when we want to allow manual entry with warnings

        Args:
            identifiers: List of identifier values to validate
            hierarchy_model: 'Product Line (GPID)' or 'Offering Tree (CID)'
            level: Specific hierarchy level (e.g., 'Product Line 2', 'CID')

        Returns:
            {
                'verified': [identifiers found in dimension table],
                'unverified': [identifiers NOT found in dimension table],
                'details': [metadata for verified identifiers]
            }
        """
        # Call existing validation
        result = self.validate_identifiers(identifiers, hierarchy_model, level)

        return {
            'verified': result['valid'],
            'unverified': result['invalid'],
            'details': result['details']
        }

    def _validate_cids(self, cid_list: List[str]) -> Dict[str, Any]:
        """Validate CIDs against dimension table (NOT assessments)

        Also checks CID_PL1_CODE, CID_PL2_CODE, CID_PL3_CODE for Product Line codes
        that exist in the CID hierarchy but are not CID identifiers themselves.
        """
        placeholders = ','.join(['?'] * len(cid_list))

        # Check CID column AND Product Line code columns (CID_PL1_CODE, CID_PL2_CODE, CID_PL3_CODE)
        # Product Line codes like '210635' exist in CID_PL2_CODE but not in CID column
        query = f"""
        SELECT DISTINCT
            COALESCE(
                CASE WHEN CID IN ({placeholders}) THEN CID ELSE NULL END,
                CASE WHEN CID_PL1_CODE IN ({placeholders}) THEN CID_PL1_CODE ELSE NULL END,
                CASE WHEN CID_PL2_CODE IN ({placeholders}) THEN CID_PL2_CODE ELSE NULL END,
                CASE WHEN CID_PL3_CODE IN ({placeholders}) THEN CID_PL3_CODE ELSE NULL END
            ) as IDENTIFIER,
            CID,
            CID_NODE_NAME,
            CID_TREE_LEVEL,
            CID_DEPARTMENT,
            CID_BUSINESS_UNIT,
            CID_PRODUCT_LINE,
            CID_DEPARTMENT AS "Division",
            DIVISION_CODE,
            BA_CODE,
            CID_PL1_CODE,
            CID_PL2_CODE,
            CID_PL3_CODE
        FROM {self.cid_dimension_view}
        WHERE CID IN ({placeholders})
           OR CID_PL1_CODE IN ({placeholders})
           OR CID_PL2_CODE IN ({placeholders})
           OR CID_PL3_CODE IN ({placeholders})
        """

        # Query has 8 placeholder groups (4 in COALESCE + 4 in WHERE), so repeat cid_list 8 times
        params = cid_list * 8

        try:
            result_df = self.session.sql(query, params).to_pandas()

            if result_df.empty:
                # Check if this is a manual entry with Division metadata in session state
                if hasattr(st, 'session_state') and hasattr(st.session_state, 'manual_entry_division'):
                    manual_div = st.session_state.get('manual_entry_division')
                    manual_ba = st.session_state.get('manual_entry_ba')

                    if manual_div:
                        # Create mock detail dict for manual entry with Division for RLS
                        manual_details = []
                        for cid in cid_list:
                            manual_details.append({
                                'CID': cid,
                                'IDENTIFIER': cid,
                                'CID_NODE_NAME': 'Manual Entry',
                                'CID_TREE_LEVEL': None,
                                'CID_DEPARTMENT': manual_div,
                                'CID_BUSINESS_UNIT': manual_div,
                                'CID_PRODUCT_LINE': None,
                                'Division': manual_div,  # Required for RLS check
                                'DIVISION_CODE': manual_div[:4],
                                'BA_CODE': manual_ba,
                                '_MANUAL_ENTRY': True  # Flag to indicate this is manual
                            })

                        # Return as valid with manual metadata
                        return {
                            'valid': cid_list,
                            'invalid': [],
                            'details': manual_details
                        }

                # No manual entry metadata - return as invalid
                return {'valid': [], 'invalid': cid_list, 'details': []}

            # Use IDENTIFIER column which contains matched value (CID or PL code)
            valid_identifiers = result_df['IDENTIFIER'].dropna().unique().tolist()
            invalid_cids = [cid for cid in cid_list if cid not in valid_identifiers]

            # For invalid CIDs, check if we have manual entry metadata
            if invalid_cids and hasattr(st, 'session_state'):
                manual_div = st.session_state.get('manual_entry_division')
                manual_ba = st.session_state.get('manual_entry_ba')

                if manual_div:
                    # Add manual entries to details
                    manual_details = result_df.to_dict('records')
                    for cid in invalid_cids:
                        manual_details.append({
                            'CID': cid,
                            'IDENTIFIER': cid,
                            'CID_NODE_NAME': 'Manual Entry',
                            'CID_TREE_LEVEL': None,
                            'CID_DEPARTMENT': manual_div,
                            'CID_BUSINESS_UNIT': manual_div,
                            'CID_PRODUCT_LINE': None,
                            'Division': manual_div,  # Required for RLS check
                            'DIVISION_CODE': manual_div[:4],
                            'BA_CODE': manual_ba,
                            '_MANUAL_ENTRY': True
                        })

                    # Move invalid CIDs to valid (they have manual metadata)
                    return {
                        'valid': valid_identifiers + invalid_cids,
                        'invalid': [],
                        'details': manual_details
                    }

            return {
                'valid': valid_identifiers,
                'invalid': invalid_cids,
                'details': result_df.to_dict('records')
            }

        except Exception as e:
            error_msg = str(e)
            st.error(f"❌ **Database Error Validating CIDs**")
            st.error(f"Error: {error_msg}")

            # Check if this is the known view schema mismatch error
            if "declared" in error_msg and "column(s)" in error_msg and "produces" in error_msg:
                st.warning("""
                ⚠️ **Database Administration Required**

                The CID dimension view has a schema mismatch. This is NOT a code issue.

                **Root Cause:** The underlying table `PERSISTENT_COMMON."Dimension Product Line GPID CID"`
                was updated with new columns, but the view definition was not refreshed.

                **Action Required:** Database administrator must recreate the view to match the new schema.

                **Workaround:** You can proceed with manual entry, but identifier validation is temporarily unavailable.
                """)

            # Return all as invalid since we can't validate
            return {'valid': [], 'invalid': cid_list, 'details': []}

    def detect_cid_pl_codes(self, identifiers: List[str]) -> Dict[str, Any]:
        """
        Detect if any identifiers are CID Product Line codes (not actual CIDs).

        PL codes exist in CID_PL1_CODE, CID_PL2_CODE, or CID_PL3_CODE columns
        but NOT in the CID column itself.

        Returns:
            {
                'pl_codes': {
                    '210635': {'pl_level': 'PL2', 'cid_count': 6, 'cids': [...], 'division': 'ELDS'},
                    ...
                },
                'actual_cids': ['9AAC30400091', ...],  # Real CID identifiers
                'unverified': ['unknown123', ...]  # Not found anywhere
            }
        """
        result = {
            'pl_codes': {},
            'actual_cids': [],
            'unverified': []
        }

        if not identifiers:
            return result

        for identifier in identifiers:
            identifier = str(identifier).strip()

            # First check if it's an actual CID
            cid_check_query = f"""
            SELECT CID, CID_TREE_LEVEL, CID_DEPARTMENT, DIVISION_CODE
            FROM {self.cid_dimension_view}
            WHERE CID = ?
            LIMIT 1
            """
            try:
                cid_result = self.session.sql(cid_check_query, [identifier]).to_pandas()
                if not cid_result.empty:
                    # It's an actual CID
                    result['actual_cids'].append(identifier)
                    continue
            except Exception as e:
                st.warning(f"Error checking CID {identifier}: {e}")

            # Not a CID - check if it's a PL code
            pl_check_query = f"""
            SELECT
                CID,
                CID_TREE_LEVEL,
                CID_NODE_NAME,
                CID_DEPARTMENT,
                DIVISION_CODE,
                BA_CODE,
                CID_PL1_CODE,
                CID_PL2_CODE,
                CID_PL3_CODE,
                CASE
                    WHEN CID_PL1_CODE = ? THEN 'PL1'
                    WHEN CID_PL2_CODE = ? THEN 'PL2'
                    WHEN CID_PL3_CODE = ? THEN 'PL3'
                END as PL_LEVEL
            FROM {self.cid_dimension_view}
            WHERE CID_PL1_CODE = ? OR CID_PL2_CODE = ? OR CID_PL3_CODE = ?
            """
            try:
                pl_result = self.session.sql(pl_check_query, [identifier] * 6).to_pandas()
                if not pl_result.empty:
                    # It's a PL code - get all CIDs under it
                    pl_level = pl_result['PL_LEVEL'].iloc[0]
                    cids = pl_result['CID'].unique().tolist()
                    division = pl_result['CID_DEPARTMENT'].iloc[0] if 'CID_DEPARTMENT' in pl_result.columns else None

                    # Get CID details with tree levels
                    cid_details = []
                    for _, row in pl_result.iterrows():
                        cid_details.append({
                            'cid': row['CID'],
                            'tree_level': int(row['CID_TREE_LEVEL']) if pd.notna(row['CID_TREE_LEVEL']) else None,
                            'cid_level': f"CID Level {int(row['CID_TREE_LEVEL']) - 1}" if pd.notna(row['CID_TREE_LEVEL']) else None,
                            'name': row['CID_NODE_NAME'],
                            'division': row['CID_DEPARTMENT'],
                            'division_code': row['DIVISION_CODE'],
                            'ba_code': row['BA_CODE']
                        })

                    result['pl_codes'][identifier] = {
                        'pl_level': pl_level,
                        'cid_count': len(cids),
                        'cids': cids,
                        'cid_details': cid_details,
                        'division': division
                    }
                else:
                    # Not found anywhere
                    result['unverified'].append(identifier)
            except Exception as e:
                st.warning(f"Error checking PL code {identifier}: {e}")
                result['unverified'].append(identifier)

        return result

    def _validate_product_group_codes(self, identifier_list: List[str]) -> Dict[str, Any]:
        """Special validation for Product Group codes against dimension table (NOT assessments)"""
        valid_identifiers = []
        invalid_identifiers = []
        details = []

        for identifier in identifier_list:
            identifier = str(identifier).strip()

            # Try exact match first
            query_exact = f"""
            SELECT DISTINCT
                PRODUCT_GROUP as IDENTIFIER,
                DIVISION,
                PRODUCT_GROUP,
                BUSINESS_UNIT
            FROM {self.gpid_dimension_view}
            WHERE PRODUCT_GROUP = ?
            """

            try:
                result_df = self.session.sql(query_exact, [identifier]).to_pandas()

                if not result_df.empty:
                    # Exact match found
                    valid_identifiers.append(identifier)
                    details.extend(result_df.to_dict('records'))
                    continue

            except Exception:
                pass

            # If no exact match and identifier looks like a 4-digit code, try partial match
            if identifier.isdigit() and len(identifier) == 4:
                query_partial = f"""
                SELECT DISTINCT
                    PRODUCT_GROUP as IDENTIFIER,
                    DIVISION,
                    PRODUCT_GROUP,
                    BUSINESS_UNIT
                FROM {self.gpid_dimension_view}
                WHERE PRODUCT_GROUP LIKE ? || '%'
                """

                try:
                    result_df = self.session.sql(query_partial, [identifier]).to_pandas()

                    if not result_df.empty:
                        # Found match by code prefix - use the full Product Group name as the valid identifier
                        full_name = result_df.iloc[0]['IDENTIFIER']
                        valid_identifiers.append(full_name)
                        details.extend(result_df.to_dict('records'))
                        st.info(f"✅ Found Product Group codes starting with '{identifier}' - treating as Product Group level")
                        continue

                except Exception:
                    pass

            # No match found
            invalid_identifiers.append(identifier)

        return {
            'valid': valid_identifiers,
            'invalid': invalid_identifiers,
            'details': details
        }

    def _validate_gpids(self, identifier_list: List[str], level: str) -> Dict[str, Any]:
        """Validate GPIDs/product lines against dimension table (NOT assessments)"""
        # Use dimension view column names
        column = self.gpid_dimension_hierarchy.get(level)
        if not column:
            return {'valid': [], 'invalid': identifier_list, 'details': []}

        # Special handling for Product Group codes (like "4383" -> "4383 PLC Products")
        if level == "Product Group":
            return self._validate_product_group_codes(identifier_list)

        placeholders = ','.join(['?'] * len(identifier_list))

        # Query dimension view directly (contains ALL possible identifiers)
        query = f"""
        SELECT DISTINCT
            {column} as IDENTIFIER,
            DIVISION,
            PRODUCT_GROUP,
            BUSINESS_UNIT
        FROM {self.gpid_dimension_view}
        WHERE {column} IN ({placeholders})
        """

        try:
            result_df = self.session.sql(query, identifier_list).to_pandas()

            if result_df.empty:
                # Check if this is a manual entry with Division metadata in session state
                if hasattr(st, 'session_state') and hasattr(st.session_state, 'manual_entry_division'):
                    manual_div = st.session_state.get('manual_entry_division')
                    manual_ba = st.session_state.get('manual_entry_ba')

                    if manual_div:
                        # Create mock detail dict for manual entry with Division for RLS
                        manual_details = []
                        for identifier in identifier_list:
                            manual_details.append({
                                'IDENTIFIER': identifier,
                                'DIVISION': manual_div,
                                'Division': manual_div,  # Required for RLS check
                                'PRODUCT_GROUP': 'Manual Entry',
                                'BUSINESS_UNIT': manual_div,
                                'BA_CODE': manual_ba,
                                '_MANUAL_ENTRY': True  # Flag to indicate this is manual
                            })

                        # Return as valid with manual metadata
                        return {
                            'valid': identifier_list,
                            'invalid': [],
                            'details': manual_details
                        }

                # No manual entry metadata - return as invalid
                return {'valid': [], 'invalid': identifier_list, 'details': []}

            valid_ids = result_df['IDENTIFIER'].tolist()
            invalid_ids = [i for i in identifier_list if i not in valid_ids]

            # For invalid identifiers, check if we have manual entry metadata
            if invalid_ids and hasattr(st, 'session_state'):
                manual_div = st.session_state.get('manual_entry_division')
                manual_ba = st.session_state.get('manual_entry_ba')

                if manual_div:
                    # Add manual entries to details
                    manual_details = result_df.to_dict('records')
                    for identifier in invalid_ids:
                        manual_details.append({
                            'IDENTIFIER': identifier,
                            'DIVISION': manual_div,
                            'Division': manual_div,  # Required for RLS check
                            'PRODUCT_GROUP': 'Manual Entry',
                            'BUSINESS_UNIT': manual_div,
                            'BA_CODE': manual_ba,
                            '_MANUAL_ENTRY': True
                        })

                    # Move invalid identifiers to valid (they have manual metadata)
                    return {
                        'valid': valid_ids + invalid_ids,
                        'invalid': [],
                        'details': manual_details
                    }

            return {
                'valid': valid_ids,
                'invalid': invalid_ids,
                'details': result_df.to_dict('records')
            }

        except Exception as e:
            st.error(f"Error validating identifiers: {str(e)}")
            return {'valid': [], 'invalid': identifier_list, 'details': []}
    
    def verify_identifiers_batch(self, identifiers: List[str], level: str, hierarchy_model: str = "Product Line (GPID)") -> Dict[str, bool]:
        """
        Batch verify multiple identifiers exist in dimension table
        Returns dict mapping identifier -> exists (True/False)
        Much faster than calling verify_identifier_exists in a loop
        Works for both GPID and CID hierarchies
        """
        if not identifiers:
            return {}

        # Clean identifiers
        clean_ids = [str(id).strip() for id in identifiers]

        # Create placeholders for IN clause
        placeholders = ','.join(['?'] * len(clean_ids))

        if hierarchy_model == "Offering Tree (CID)":
            # For CID, use CID dimension view and column mapping
            from config import CID_COLUMN_MAPPINGS
            column = CID_COLUMN_MAPPINGS["identifier"].get(level, 'CID')

            query = f"""
            SELECT DISTINCT {column} as IDENTIFIER
            FROM {self.cid_dimension_view}
            WHERE {column} IN ({placeholders})
            """
        else:
            # For GPID, use GPID dimension view
            column = self.gpid_dimension_hierarchy.get(level)
            if not column:
                return {id: False for id in identifiers}

            query = f"""
            SELECT DISTINCT TRIM({column}) as IDENTIFIER
            FROM {self.gpid_dimension_view}
            WHERE TRIM({column}) IN ({placeholders})
            """

        try:
            result = self.session.sql(query, clean_ids).to_pandas()
            found_ids = set(result['IDENTIFIER'].tolist()) if not result.empty else set()

            # Return dict with True for found, False for not found
            return {id: (id in found_ids) for id in clean_ids}
        except Exception as e:
            st.error(f"Error batch verifying {level} identifiers for {hierarchy_model}: {str(e)}")
            return {id: False for id in clean_ids}

    def verify_identifier_exists(self, identifier: str, level: str) -> bool:
        """Verify identifier exists in dimension table (NOT assessments)"""
        # Use dimension view column names (no quotes, uppercase)
        column = self.gpid_dimension_hierarchy.get(level)
        if not column:
            return False

        identifier = str(identifier).strip()

        # Special handling for Product Group (partial match)
        if level == "Product Group":
            query = f"""
            SELECT COUNT(*) as CNT
            FROM {self.gpid_dimension_view}
            WHERE ({column} LIKE ? || '%' OR {column} = ?)
            LIMIT 1
            """
            try:
                result = self.session.sql(query, [identifier, identifier]).to_pandas()
                count = result.iloc[0]['CNT'] if not result.empty else 0
                return count > 0
            except Exception as e:
                st.error(f"Error verifying {level} '{identifier}': {str(e)}")
                return False

        # For other levels, exact match
        query = f"""
        SELECT COUNT(*) as CNT
        FROM {self.gpid_dimension_view}
        WHERE TRIM({column}) = TRIM(?)
        LIMIT 1
        """

        try:
            result = self.session.sql(query, [identifier]).to_pandas()
            count = result.iloc[0]['CNT'] if not result.empty else 0
            return count > 0
        except Exception as e:
            st.error(f"Error verifying {level} '{identifier}': {str(e)}")
            return False

    def verify_cid_exists(self, cid: str) -> bool:
        """Verify CID exists in dimension table (NOT assessments)"""
        if not cid:
            return False

        cid = str(cid).strip()

        query = f"""
        SELECT COUNT(*) as CNT
        FROM {self.cid_dimension_view}
        WHERE TRIM(CID) = TRIM(?)
        LIMIT 1
        """

        try:
            result = self.session.sql(query, [cid]).to_pandas()
            count = result.iloc[0]['CNT'] if not result.empty else 0
            return count > 0
        except Exception as e:
            st.error(f"Error verifying CID '{cid}': {str(e)}")
            return False

    # ============ RLS PERMISSIONS ============
    
    def get_allowed_scope(self) -> pd.DataFrame:
        """Get user's allowed divisions from RLS (not cached)"""
        current_user = st.session_state.get('username', 'UNKNOWN')

        try:
            query = f"""
            SELECT SPLIT_PART(DIVISION, ' ', 1) as DIVISION
            FROM TABLE(RLS.ESG_APPLY_RLS('ESG_CIRCULARITY', 0, 2))
            """
            result = self.session.sql(query).to_pandas()

            # Log for security audit
            from SERVICES.logging_service import logger
            logger.info(f"RLS scope check for user: {current_user}, divisions: {len(result)}")

            return result
        except Exception as e:
            st.error(f"Error getting permissions: {str(e)}")
            return pd.DataFrame()
    
    def check_rls_permission(self, identifiers: List[str],
                            hierarchy_model: str,
                            details: List[Dict]) -> Tuple[List[str], List[str]]:
        """
        Check RLS permissions for identifiers
        Returns: (allowed_ids, blocked_ids)
        """
        # Check for dev bypass
        if st.session_state.get('dev_bypass_rls', False):
            st.warning("DEV MODE: RLS bypass enabled")
            return identifiers, []

        # Get allowed divisions
        allowed_scope = self.get_allowed_scope()
        if allowed_scope.empty:
            st.error("🔍 DEBUG: RLS scope is EMPTY - no divisions returned from RLS.ESG_APPLY_RLS")
            return [], identifiers

        allowed_divs = set(allowed_scope['DIVISION'].str[:4])

        # ALWAYS show debug info for RLS checks (helps diagnose access issues)
        from config import is_current_user_admin
        is_admin = is_current_user_admin()
        show_debug = is_admin or st.session_state.get('debug_mode', False)

        if show_debug:
            st.info(f"🔧 [ADMIN ONLY] 🔍 RLS Check Debug:\n- User: {st.session_state.get('username', 'UNKNOWN')}\n- Allowed divisions: {list(allowed_divs)}\n- Checking {len(identifiers)} identifier(s)")

            # Warn about verbose debug being disabled for large batches
            if len(identifiers) >= 50:
                st.warning(f"🔧 [ADMIN ONLY] ⚡ **Performance Mode**: Verbose debug output disabled for batch of {len(identifiers)} identifiers (would cause 15+ min freeze). Summary will be shown at the end.")

        allowed_ids = []
        blocked_ids = []

        # Create lookup dict for details (unified table uses consistent naming)
        if hierarchy_model == "Offering Tree (CID)":
            detail_lookup = {d.get('IDENTIFIER'): d for d in details}
        else:
            detail_lookup = {d.get('IDENTIFIER'): d for d in details}

        # PERFORMANCE: Only show verbose debug for small batches (< 50 identifiers)
        # For large batches, verbose debug causes 5000+ st.write() calls taking 15+ minutes
        show_verbose_debug = show_debug and len(identifiers) < 50

        for identifier in identifiers:
            detail = detail_lookup.get(identifier, {})

            # Get division - check both 'Division' (mixed case) and 'DIVISION' (uppercase)
            # because different queries return different column name cases
            division_full = str(detail.get('Division') or detail.get('DIVISION', 'UNKNOWN'))
            division = division_full[:4]

            # Show verbose debug only for small batches (prevents 15+ min freeze for 1360 items)
            if show_verbose_debug:
                st.write(f"🔧 [ADMIN ONLY]   • Identifier: `{identifier}`")
                st.write(f"🔧 [ADMIN ONLY]     - Full Division: `{division_full}`")
                st.write(f"🔧 [ADMIN ONLY]     - Division (4 chars): `{division}`")
                st.write(f"🔧 [ADMIN ONLY]     - Match found: {division in allowed_divs}")
                st.write(f"🔧 [ADMIN ONLY]     - Detail received: {detail}")

            if division in allowed_divs:
                allowed_ids.append(identifier)
            else:
                blocked_ids.append(identifier)
                # Show error details only for small batches
                if show_verbose_debug:
                    st.error(f"🔧 [ADMIN ONLY] ❌ BLOCKED: `{identifier}` - Division `{division}` not in {list(allowed_divs)}")

        # Show summary for large batches (admin only)
        if show_debug and len(identifiers) >= 50:
            st.success(f"🔧 [ADMIN ONLY] ✅ **RLS Check Complete**: {len(allowed_ids)} allowed, {len(blocked_ids)} blocked")
            if blocked_ids:
                with st.expander(f"🔧 [ADMIN ONLY] 🔍 View Blocked Identifiers ({len(blocked_ids)})", expanded=False):
                    st.write(", ".join(blocked_ids[:20]))
                    if len(blocked_ids) > 20:
                        st.write(f"... and {len(blocked_ids) - 20} more")

        return allowed_ids, blocked_ids

    def get_identifier_details(self, identifiers: List[str],
                             hierarchy_model: str,
                             hierarchy_level: str) -> List[Dict]:
        """
        Get details for identifiers including division/department information
        Returns list of dicts with identifier details needed for RLS validation

        Lookup priority:
        1. Assessment table (includes skeleton records for unverified identifiers)
        2. Dimension views (for verified identifiers not yet assessed)
        3. Session state (for in-progress manual entries)
        4. Return UNKNOWN
        """
        if not identifiers:
            return []

        details = []

        if hierarchy_model == "Offering Tree (CID)":
            # STEP 1: Check assessment table first (includes skeleton records)
            placeholders = ','.join(['?'] * len(identifiers))

            # CRITICAL FIX: For CID hierarchy, ALWAYS use "CID" column in assessment table
            # Unlike GPID where different identifiers go in different columns,
            # CID identifiers are ALWAYS stored in the "CID" column.
            # The CID_LEVEL_X columns contain parent hierarchy codes (often NULL),
            # NOT the CID identifier itself.
            assessment_column = '"CID"'
            dimension_column = 'CID'  # Dimension view also uses CID column for the identifier

            # Query assessment table for all identifiers
            assessment_query = f"""
            SELECT DISTINCT
                {assessment_column} as IDENTIFIER,
                COALESCE(TEMP_DIVISION, "Division") AS "Division",
                CID_NODE_NAME AS "Product Name",
                CID_BUSINESS_UNIT AS "Business Unit",
                CID_PRODUCT_LINE AS "Product Line",
                IDENTIFIER_SOURCE
            FROM {self.table_name}
            WHERE {assessment_column} IN ({placeholders})
            """

            found_in_assessment = {}
            identifiers_with_null_division = []  # Track identifiers needing Division lookup
            try:
                assessment_result = self.session.sql(assessment_query, identifiers).to_pandas()
                for _, row in assessment_result.iterrows():
                    identifier_value = row['IDENTIFIER']
                    division_value = row.get('Division')
                    found_in_assessment[identifier_value] = {
                        'IDENTIFIER': identifier_value,
                        'Division': division_value,
                        'Product Name': row.get('Product Name', 'Unverified Entry'),
                        'Business Unit': row.get('Business Unit', 'UNKNOWN'),
                        'Product Line': row.get('Product Line', 'Unverified Entry')
                    }
                    # Track identifiers with NULL Division for dimension view lookup
                    if division_value is None or (isinstance(division_value, float) and pd.isna(division_value)):
                        identifiers_with_null_division.append(identifier_value)
            except Exception as e:
                # Continue to dimension view check
                pass

            # STEP 2: For identifiers not in assessment table OR with NULL Division, check dimension view
            identifiers_not_found = [i for i in identifiers if i not in found_in_assessment]
            identifiers_needing_dimension = list(set(identifiers_not_found + identifiers_with_null_division))
            found_in_dimension = {}

            if identifiers_needing_dimension:
                placeholders_dimension = ','.join(['?'] * len(identifiers_needing_dimension))
                dimension_query = f"""
                SELECT DISTINCT
                    {dimension_column} as IDENTIFIER,
                    CID_DEPARTMENT AS "Division",
                    CID_NODE_NAME AS "Product Name",
                    CID_BUSINESS_UNIT AS "Business Unit",
                    CID_PRODUCT_LINE AS "Product Line"
                FROM {self.cid_dimension_view}
                WHERE {dimension_column} IN ({placeholders_dimension})
                """

                try:
                    dimension_result = self.session.sql(dimension_query, identifiers_needing_dimension).to_pandas()
                    for _, row in dimension_result.iterrows():
                        identifier_value = row['IDENTIFIER']
                        dimension_data = {
                            'IDENTIFIER': identifier_value,
                            'Division': row.get('Division', 'UNKNOWN'),
                            'Product Name': row.get('Product Name', 'Unknown'),
                            'Business Unit': row.get('Business Unit', 'UNKNOWN'),
                            'Product Line': row.get('Product Line', 'UNKNOWN')
                        }

                        # If identifier was in assessment but had NULL Division, fill it in
                        if identifier_value in found_in_assessment and identifier_value in identifiers_with_null_division:
                            found_in_assessment[identifier_value]['Division'] = dimension_data['Division']
                        else:
                            # Identifier not in assessment table - use full dimension data
                            found_in_dimension[identifier_value] = dimension_data
                except Exception as e:
                    # Continue to session state check
                    pass

            # STEP 3: Build final details list maintaining input order
            for identifier in identifiers:
                if identifier in found_in_assessment:
                    details.append(found_in_assessment[identifier])
                elif identifier in found_in_dimension:
                    details.append(found_in_dimension[identifier])
                else:
                    # STEP 4: Check session state for in-progress manual entries
                    if hasattr(st, 'session_state'):
                        manual_div = st.session_state.get('manual_entry_division')
                        if manual_div:
                            details.append({
                                'IDENTIFIER': identifier,
                                'Division': manual_div,
                                'Product Name': 'Manual Entry',
                                'Business Unit': manual_div,
                                'Product Line': 'Manual Entry'
                            })
                            continue

                    # STEP 5: Return UNKNOWN for identifiers not found anywhere
                    details.append({
                        'IDENTIFIER': identifier,
                        'Division': 'UNKNOWN',
                        'Product Name': 'Unknown',
                        'Business Unit': 'UNKNOWN',
                        'Product Line': 'UNKNOWN'
                    })
        else:
            # For GPID hierarchy
            dimension_column = self.gpid_dimension_hierarchy.get(hierarchy_level)
            if not dimension_column:
                return []

            assessment_column = self.gpid_hierarchy.get(hierarchy_level)

            # STEP 1: Check assessment table first (includes skeleton records)
            placeholders = ','.join(['?'] * len(identifiers))
            assessment_query = f"""
            SELECT DISTINCT
                {assessment_column} as IDENTIFIER,
                COALESCE(TEMP_DIVISION, "Division") AS "Division",
                "Product Group" AS "Product Group",
                "Business Unit" AS "Business Unit",
                "Product Name" AS "Product Name",
                IDENTIFIER_SOURCE
            FROM {self.table_name}
            WHERE {assessment_column} IN ({placeholders})
            """

            found_in_assessment = {}
            try:
                assessment_result = self.session.sql(assessment_query, identifiers).to_pandas()
                for _, row in assessment_result.iterrows():
                    identifier_value = row['IDENTIFIER']
                    found_in_assessment[identifier_value] = {
                        'IDENTIFIER': identifier_value,
                        'Division': row.get('Division', 'UNKNOWN'),
                        'Product Group': row.get('Product Group', 'Unverified Entry'),
                        'Business Unit': row.get('Business Unit', 'UNKNOWN'),
                        'Product Name': row.get('Product Name', 'Unverified Entry')
                    }
            except Exception as e:
                # Continue to dimension view check
                pass

            # STEP 2: For identifiers not in assessment table, check dimension view
            identifiers_not_found = [i for i in identifiers if i not in found_in_assessment]
            found_in_dimension = {}

            if identifiers_not_found:
                placeholders_dimension = ','.join(['?'] * len(identifiers_not_found))
                dimension_query = f"""
                SELECT DISTINCT
                    {dimension_column} as IDENTIFIER,
                    DIVISION AS "Division",
                    PRODUCT_GROUP AS "Product Group",
                    BUSINESS_UNIT AS "Business Unit",
                    PRODUCT_NAME AS "Product Name"
                FROM {self.gpid_dimension_view}
                WHERE {dimension_column} IN ({placeholders_dimension})
                """

                try:
                    dimension_result = self.session.sql(dimension_query, identifiers_not_found).to_pandas()
                    for _, row in dimension_result.iterrows():
                        identifier_value = row['IDENTIFIER']
                        found_in_dimension[identifier_value] = {
                            'IDENTIFIER': identifier_value,
                            'Division': row.get('Division', 'UNKNOWN'),
                            'Product Group': row.get('Product Group', 'UNKNOWN'),
                            'Business Unit': row.get('Business Unit', 'UNKNOWN'),
                            'Product Name': row.get('Product Name', 'Unknown')
                        }
                except Exception as e:
                    # Continue to session state check
                    pass

            # STEP 3: Build final details list maintaining input order
            for identifier in identifiers:
                if identifier in found_in_assessment:
                    details.append(found_in_assessment[identifier])
                elif identifier in found_in_dimension:
                    details.append(found_in_dimension[identifier])
                else:
                    # STEP 4: Check session state for in-progress manual entries
                    if hasattr(st, 'session_state'):
                        manual_div = st.session_state.get('manual_entry_division')
                        if manual_div:
                            details.append({
                                'IDENTIFIER': identifier,
                                'Division': manual_div,
                                'Product Group': 'Manual Entry',
                                'Business Unit': manual_div,
                                'Product Name': 'Manual Entry'
                            })
                            continue

                    # STEP 5: Return UNKNOWN for identifiers not found anywhere
                    details.append({
                        'IDENTIFIER': identifier,
                        'Division': 'UNKNOWN',
                        'Product Group': 'UNKNOWN',
                        'Business Unit': 'UNKNOWN',
                        'Product Name': 'Unknown'
                    })

        return details

    def debug_table_columns(self):
        """Debug method to check what columns exist in the table"""
        try:
            query = f"DESCRIBE TABLE {self.table_name}"
            result = self.session.sql(query).to_pandas()
            st.write("**Table Columns:**")
            business_cols = result[result['name'].str.contains('BUSINESS|Business', case=False, na=False)]
            if not business_cols.empty:
                st.write("Business-related columns:")
                st.dataframe(business_cols[['name', 'type']])
            else:
                st.write("No business-related columns found")
                st.write("First 10 columns:")
                st.dataframe(result.head(10)[['name', 'type']])
        except Exception as e:
            st.error(f"Error checking table columns: {str(e)}")

    # ============ HIERARCHY OPTIONS ============
    
    def get_hierarchy_options(self, level: str,
                            hierarchy_model: str = "Product Line (GPID)") -> List[Tuple[str, str]]:
        """Get options for hierarchy dropdown with RLS filtering"""
        current_user = st.session_state.get('username', 'UNKNOWN')
        options = self._get_hierarchy_options_raw(level, hierarchy_model, current_user)

        # Optional: Show debug info for CID
        if hierarchy_model == "Offering Tree (CID)" and st.session_state.get('debug_cid', False):
            st.write(f"**Final Options for {level}:** {len(options)} options returned")

        return options

    @st.cache_data(ttl=1800, show_spinner="Loading hierarchy options...")
    def _get_hierarchy_options_raw(_self, level: str,
                            hierarchy_model: str,
                            username: str) -> List[Tuple[str, str]]:
        """Get hierarchy options (cached per user for 30 minutes)"""

        # Use dimension view for CID, RLS view for GPID
        if hierarchy_model == "Offering Tree (CID)":
            table = _self.cid_dimension_view  # Use dimension view for CID
            code_col = _self.cid_hierarchy.get(level)
            desc_col = _self.cid_descriptions.get(level)
        else:
            table = _self.rls_view  # Use RLS view for GPID
            code_col = _self.gpid_hierarchy.get(level)
            desc_col = _self.gpid_descriptions.get(level)

        if not code_col:
            return []

        # Build query with hierarchy model filtering (only for assessments table, not dimension views)
        hierarchy_filter = ""
        if hierarchy_model != "Offering Tree (CID)":  # Only for GPID using assessments table
            hierarchy_filter = " AND HIERARCHY_MODEL = 'Product Line (GPID)'"

        # SIMPLE FIX: For CID dimension view, filter by CID_TREE_LEVEL
        # CID Level X = CID_TREE_LEVEL (X + 1) because CID_TREE_LEVEL counts ROOT as level 1
        # Example: CID Level 5 → CID_TREE_LEVEL = 6
        level_filter = ""
        if hierarchy_model == "Offering Tree (CID)":
            # Extract level number from level name (e.g., "CID Level 5" -> 5)
            import re
            level_match = re.search(r'Level (\d+)', level)
            if level_match:
                level_num = int(level_match.group(1))
                tree_level = level_num + 1  # Add 1 for off-by-one (ROOT = level 1)
                level_filter = f" AND CID_TREE_LEVEL = {tree_level}"

        if code_col != desc_col:
            query = f"""
            SELECT DISTINCT
                {code_col} as CODE,
                {desc_col} as DESCRIPTION
            FROM {table}
            WHERE {code_col} IS NOT NULL{hierarchy_filter}{level_filter}
            ORDER BY {code_col}
            """
        else:
            query = f"""
            SELECT DISTINCT
                {code_col} as VALUE
            FROM {table}
            WHERE {code_col} IS NOT NULL{hierarchy_filter}{level_filter}
            ORDER BY {code_col}
            """
        
        try:
            df = _self.session.sql(query).to_pandas()

            # Debug: Show query and results for CID troubleshooting (only in debug mode)
            if hierarchy_model == "Offering Tree (CID)" and st.session_state.get('debug_cid', False):
                # Show query for dimension view
                st.write(f"**Debug CID Query for {level}:**")
                st.code(query)
                st.write(f"**Results:** {len(df)} rows found")
                if not df.empty:
                    st.dataframe(df.head(3))

            if df.empty:
                if hierarchy_model == "Offering Tree (CID)" and st.session_state.get('debug_cid', False):
                    st.warning(f"No data found for CID {level} in dimension view.")
                return []
            
            if code_col != desc_col:
                results = []
                for _, row in df.iterrows():
                    code = str(row['CODE']) if pd.notna(row['CODE']) else ''
                    desc = str(row['DESCRIPTION']) if pd.notna(row['DESCRIPTION']) else ''
                    
                    # FIX: Check if description already contains the code
                    if desc and code:
                        if desc.startswith(f"{code} -") or desc.startswith(f"{code} "):
                            # Description already has the code, use as-is
                            display_value = desc
                        else:
                            # Description doesn't have code, combine them
                            display_value = f"{code} - {desc}"
                    else:
                        display_value = code if code else desc
                    
                    results.append((code, display_value))
                return results
            else:
                # Single column case
                return [(str(row['VALUE']), str(row['VALUE'])) 
                    for _, row in df.iterrows() if pd.notna(row['VALUE'])]
            
        except Exception as e:
            st.error(f"Error getting options: {str(e)}")
            return []
    
    def get_cid_hierarchy_for_selection(self, parent_level: str = None,
                                   parent_value: str = None) -> pd.DataFrame:
        """
        Get CID hierarchy for cascading selection from dimension view

        Args:
            parent_level: Parent level name (e.g., "CID Level 1", "CID Level 2")
            parent_value: Parent CID identifier to filter by

        Returns:
            DataFrame with CID codes and names for all 8 levels
        """
        # Query dimension view for all 8 levels
        base_query = f"""
        SELECT DISTINCT
            CID_LEVEL_1,
            CID_LEVEL_1_NAME,
            CID_LEVEL_2,
            CID_LEVEL_2_NAME,
            CID_LEVEL_3,
            CID_LEVEL_3_NAME,
            CID_LEVEL_4,
            CID_LEVEL_4_NAME,
            CID_LEVEL_5,
            CID_LEVEL_5_NAME,
            CID_LEVEL_6,
            CID_LEVEL_6_NAME,
            CID_LEVEL_7,
            CID_LEVEL_7_NAME,
            CID_LEVEL_8,
            CID_LEVEL_8_NAME,
            CID,
            CID_NODE_NAME,
            CID_TREE_LEVEL
        FROM {self.cid_dimension_view}
        WHERE 1=1
        """

        # Add parent filter if specified
        if parent_level and parent_value:
            from config import CID_COLUMN_MAPPINGS
            id_column = CID_COLUMN_MAPPINGS["identifier"].get(parent_level)
            if id_column:
                base_query += f' AND {id_column} = ?'

        base_query += " ORDER BY CID_TREE_LEVEL, CID_LEVEL_1, CID_LEVEL_2, CID_LEVEL_3, CID_LEVEL_4, CID_LEVEL_5, CID_LEVEL_6, CID_LEVEL_7, CID_LEVEL_8 LIMIT 10000"

        try:
            if parent_value:
                return self.session.sql(base_query, [parent_value]).to_pandas()
            else:
                return self.session.sql(base_query).to_pandas()
        except Exception as e:
            st.error(f"Error getting CID hierarchy: {str(e)}")
            return pd.DataFrame()
    
    # ============ DATA RETRIEVAL ============

    def get_data(self, identifier: str, hierarchy_level: str,
                hierarchy_model: str = "Product Line (GPID)") -> pd.DataFrame:
        """Get assessment data for an identifier"""

        if hierarchy_model == "Offering Tree (CID)":
            # For CID, get from RLS view
            query = f"""
            SELECT * FROM {self.rls_view}
            WHERE "CID" = ? AND HIERARCHY_MODEL = 'Offering Tree (CID)'
            """
        else:
            column = self.gpid_hierarchy.get(hierarchy_level)
            if not column:
                return pd.DataFrame()

            query = f"""
            SELECT * FROM {self.rls_view}
            WHERE {column} = ? AND HIERARCHY_MODEL = 'Product Line (GPID)'
            """

        try:
            return self.session.sql(query, [identifier]).to_pandas()
        except Exception as e:
            st.error(f"Error getting data: {str(e)}")
            return pd.DataFrame()

    def get_data_batch(self, identifiers: List[str], hierarchy_level: str,
                       hierarchy_model: str = "Product Line (GPID)") -> pd.DataFrame:
        """
        Get assessment data for multiple identifiers at once (batch query)

        Args:
            identifiers: List of identifier values to query
            hierarchy_level: Hierarchy level (e.g., 'GP ID', 'Product Line 2', 'CID')
            hierarchy_model: 'Product Line (GPID)' or 'Offering Tree (CID)'

        Returns:
            DataFrame with all matching assessments (includes IDENTIFIER column to distinguish)

        Performance: Uses single query with IN clause instead of N individual queries,
        reducing 17 queries to 1 query (17x speedup).
        """
        if not identifiers:
            return pd.DataFrame()

        try:
            # Create placeholders for IN clause
            placeholders = ','.join(['?'] * len(identifiers))

            if hierarchy_model == "Offering Tree (CID)":
                # For CID, get from RLS view
                query = f"""
                SELECT * FROM {self.rls_view}
                WHERE "CID" IN ({placeholders})
                AND HIERARCHY_MODEL = 'Offering Tree (CID)'
                """
            else:
                # For GPID, get column name for level
                column = self.gpid_hierarchy.get(hierarchy_level)
                if not column:
                    return pd.DataFrame()

                query = f"""
                SELECT * FROM {self.rls_view}
                WHERE {column} IN ({placeholders})
                AND HIERARCHY_MODEL = 'Product Line (GPID)'
                """

            result = self.session.sql(query, identifiers).to_pandas()
            logger.debug(f"Batch query returned {len(result)} rows for {len(identifiers)} identifiers")
            return result

        except Exception as e:
            st.error(f"Error getting batch data: {str(e)}")
            return pd.DataFrame()

    def get_child_count(self, identifier: str, hierarchy_level: str,
                       hierarchy_model: str = "Product Line (GPID)") -> int:
        """Get count of children under this level"""

        if hierarchy_model == "Offering Tree (CID)":
            children = self._get_child_cids(identifier)
            return len(children)
        else:
            column = self.gpid_hierarchy.get(hierarchy_level)
            if not column:
                return 0

            query = f"""
            SELECT COUNT(DISTINCT "GP ID") as CNT
            FROM {self.rls_view}
            WHERE {column} = ? AND HIERARCHY_MODEL = 'Product Line (GPID)'
            """

            try:
                result = self.session.sql(query, [identifier]).to_pandas()
                return int(result.iloc[0]['CNT']) if not result.empty else 0
            except Exception as e:
                import logging
                logging.error(f"Error getting child count for '{identifier}' at level '{hierarchy_level}': {e}")
                return 0
    
    def _get_child_cids(self, parent_cid: str) -> List[str]:
        """
        Get child CIDs from dimension view based on 8-level hierarchy structure

        A child CID is one that:
        1. Has the same path from root to parent level
        2. Is at a deeper level (higher tree_level number)

        Example: If parent is at Level 3, children are at Levels 4-8
        and have matching CID_LEVEL_1, CID_LEVEL_2, CID_LEVEL_3 values
        """
        try:
            # First, get the parent's information
            parent_query = f"""
            SELECT
                CID,
                CID_TREE_LEVEL,
                CID_LEVEL_1,
                CID_LEVEL_2,
                CID_LEVEL_3,
                CID_LEVEL_4,
                CID_LEVEL_5,
                CID_LEVEL_6,
                CID_LEVEL_7,
                CID_LEVEL_8
            FROM {self.cid_dimension_view}
            WHERE CID = ?
            LIMIT 1
            """

            parent_result = self.session.sql(parent_query, [parent_cid]).to_pandas()

            if parent_result.empty:
                return []

            parent_row = parent_result.iloc[0]
            parent_cid_value = str(parent_cid).strip()

            # Determine actual parent level by checking which CID_LEVEL_X column contains the parent CID
            # DO NOT use CID_TREE_LEVEL as it counts ROOT as level 1 (off-by-one error)
            parent_level = None
            for level in range(1, 9):  # Check levels 1-8
                level_col = f"CID_LEVEL_{level}"
                level_value = parent_row.get(level_col)
                if pd.notna(level_value) and str(level_value).strip() == parent_cid_value:
                    parent_level = level
                    break

            if parent_level is None:
                # Parent CID not found in any CID_LEVEL_X column
                logger.error(f"Parent CID '{parent_cid}' not found in any CID_LEVEL_X column")
                return []

            # Build WHERE clause to match parent path
            # Children must have same values for levels 1 through parent_level
            # and exist at a level > parent_level
            where_conditions = []
            params = []

            # Match parent path (CID_LEVEL_1 through CID_LEVEL_parent_level must match)
            for level in range(1, parent_level + 1):
                level_col = f"CID_LEVEL_{level}"
                level_value = parent_row[level_col]
                if pd.notna(level_value):
                    where_conditions.append(f"{level_col} = ?")
                    params.append(level_value)

            # Children must have a value in at least one level beyond the parent
            # (CID_LEVEL_{parent_level + 1} through CID_LEVEL_8 must have at least one non-null value)
            child_level_conditions = []
            for level in range(parent_level + 1, 9):  # Levels parent+1 through 8
                child_level_conditions.append(f"CID_LEVEL_{level} IS NOT NULL")

            if child_level_conditions:
                where_conditions.append(f"({' OR '.join(child_level_conditions)})")

            where_clause = " AND ".join(where_conditions)

            # Query for children
            children_query = f"""
            SELECT DISTINCT CID
            FROM {self.cid_dimension_view}
            WHERE {where_clause}
            ORDER BY CID_TREE_LEVEL, CID
            LIMIT 1000
            """

            children_result = self.session.sql(children_query, params).to_pandas()
            return children_result['CID'].tolist() if not children_result.empty else []

        except Exception as e:
            logger.error(f"Error getting child CIDs for parent '{parent_cid}'", exception=str(e))
            return []
    
    def _get_child_gpids(self, identifier: str, level: str) -> List[str]:
        """Get child GP IDs"""
        column = self.gpid_hierarchy.get(level)
        if not column:
            return []
        
        query = f"""
        SELECT DISTINCT "GP ID"
        FROM {self.rls_view}
        WHERE {column} = ?
            AND "GP ID" IS NOT NULL
            AND HIERARCHY_MODEL = 'Product Line (GPID)'
        """
        
        try:
            result = self.session.sql(query, [identifier]).to_pandas()
            return result['GP ID'].tolist() if not result.empty else []
        except Exception as e:
            import logging
            logging.error(f"Error getting child GPIDs for '{identifier}' at level '{level}': {e}")
            return []
    
    # ============ DATA SAVING ============
    
     
    def save_assessment_data(self, identifiers: List[str],
                        hierarchy_model: str,
                        hierarchy_level: str,
                        data: Dict[str, Any],
                        inherit_to_children: bool = False,
                        delta_mode: bool = False,
                        unverified_identifiers: List[str] = None,
                        identifier_source: str = 'VERIFIED') -> Dict[str, Any]:
        """
        Save assessment data with transaction support for batch operations

        Args:
            identifiers: List of identifiers to save
            hierarchy_model: 'Product Line (GPID)' or 'Offering Tree (CID)'
            hierarchy_level: Specific level in hierarchy
            data: Assessment data to save
            inherit_to_children: Whether to propagate to child identifiers
            delta_mode: Whether to only save changed fields
            unverified_identifiers: List of identifiers not found in dimension table
            identifier_source: Source of identifier ('VERIFIED', 'MANUAL_ENTRY', 'EXCEL_IMPORT')
        """
        # Use transactions for batch operations to ensure atomicity
        use_transaction = len(identifiers) > 1

        if use_transaction:
            try:
                # Begin transaction
                self.session.sql("BEGIN TRANSACTION").collect()
                logger.info(f"Transaction started for batch save of {len(identifiers)} items")

                # Perform saves within transaction
                result = self._save_assessment_data_internal(
                    identifiers, hierarchy_model, hierarchy_level,
                    data, inherit_to_children, delta_mode,
                    unverified_identifiers, identifier_source
                )

                # Commit transaction if successful
                if result.get('success', False):
                    self.session.sql("COMMIT").collect()
                    logger.info(f"Transaction committed - saved {result.get('saved', 0)} items")
                else:
                    self.session.sql("ROLLBACK").collect()
                    logger.warning("Transaction rolled back - no changes were saved")

                return result

            except Exception as e:
                # Rollback on any error
                try:
                    self.session.sql("ROLLBACK").collect()
                    logger.error("Transaction rolled back due to exception", exception=e)
                except Exception as rollback_error:
                    logger.error(f"Failed to rollback transaction: {rollback_error}", exception=e)

                return {'success': False, 'error': str(e), 'saved': 0, 'total': len(identifiers)}
        else:
            # Single item - no transaction needed
            return self._save_assessment_data_internal(
                identifiers, hierarchy_model, hierarchy_level,
                data, inherit_to_children, delta_mode,
                unverified_identifiers, identifier_source
            )

    def _save_assessment_data_internal(self, identifiers: List[str],
                        hierarchy_model: str,
                        hierarchy_level: str,
                        data: Dict[str, Any],
                        inherit_to_children: bool = False,
                        delta_mode: bool = False,
                        unverified_identifiers: List[str] = None,
                        identifier_source: str = 'VERIFIED') -> Dict[str, Any]:
        """Internal save method - called by save_assessment_data with or without transaction"""
        try:
            # DEBUG: Show save parameters at entry point
            if hasattr(st, 'session_state') and st.session_state.get('effective_is_admin', False):
                st.info(f"""
                🔧 [DEBUG] Save operation starting:
                - Identifiers: {identifiers}
                - Unverified identifiers: {unverified_identifiers}
                - Identifier source: {identifier_source}
                - Hierarchy: {hierarchy_model} / {hierarchy_level}
                - Manual entry session state:
                  * Division: {st.session_state.get('manual_entry_division')}
                  * BA: {st.session_state.get('manual_entry_ba')}
                  * PG: {st.session_state.get('manual_entry_product_group')}
                """)

            # Import cache manager
            from SERVICES.cache_manager import CacheManager

            # Clear cache for affected identifiers (selective clearing)
            for identifier in identifiers:
                CacheManager.clear_data_cache(identifier=identifier)

            success_count = 0
            unchanged_count = 0
            failed_items = []
            updated_fields_summary = []  # Initialize the list

            for identifier in identifiers:
                if delta_mode:
                    existing_data = self.get_data(identifier, hierarchy_level, hierarchy_model)
                    comparison = self._compare_for_delta(data, existing_data)
                    
                    if not comparison['has_changes']:
                        unchanged_count += 1
                        continue
                    
                    save_data = comparison['changes']
                    save_data['ASSESSMENT_STATUS'] = 'Updated'
                    save_data['MODIFICATION_TYPE'] = 'DELTA_UPDATE'
                else:
                    save_data = data.copy()
                    save_data['ASSESSMENT_STATUS'] = 'Direct'

                # Add metadata
                save_data['HIERARCHY_MODEL'] = hierarchy_model
                save_data['ASSESSMENT_HIERARCHY_LEVEL'] = hierarchy_level

                # Add identifier tracking columns
                if unverified_identifiers and identifier in unverified_identifiers:
                    # This identifier is unverified (manual entry)
                    save_data['IDENTIFIER_SOURCE'] = identifier_source
                    save_data['IDENTIFIER_LEVEL'] = hierarchy_level
                    save_data['FLAG_REVIEW_NEEDED'] = True
                    save_data['IDENTIFIER_VERIFIED_DATE'] = None

                    # Add temporary manual entry metadata from session state
                    if hasattr(st, 'session_state'):
                        save_data['TEMP_DIVISION'] = st.session_state.get('manual_entry_division')
                        save_data['TEMP_BUSINESS_AREA'] = st.session_state.get('manual_entry_ba')
                        save_data['TEMP_PRODUCT_GROUP'] = st.session_state.get('manual_entry_product_group')

                        # DEBUG: Show what's being saved for manual entries
                        if st.session_state.get('effective_is_admin', False):
                            st.info(f"""
                            🔧 [DEBUG] Manual Entry Metadata for {identifier}:
                            - TEMP_DIVISION: {save_data['TEMP_DIVISION']}
                            - TEMP_BUSINESS_AREA: {save_data['TEMP_BUSINESS_AREA']}
                            - TEMP_PRODUCT_GROUP: {save_data['TEMP_PRODUCT_GROUP']}
                            - IDENTIFIER_SOURCE: {save_data['IDENTIFIER_SOURCE']}
                            """)
                else:
                    # This identifier is verified
                    save_data['IDENTIFIER_SOURCE'] = 'VERIFIED'
                    save_data['IDENTIFIER_LEVEL'] = hierarchy_level
                    save_data['FLAG_REVIEW_NEEDED'] = False
                    save_data['IDENTIFIER_VERIFIED_DATE'] = 'CURRENT_TIMESTAMP()'  # Will be converted to timestamp in SQL

                    # Clear TEMP fields for verified identifiers
                    save_data['TEMP_DIVISION'] = None
                    save_data['TEMP_BUSINESS_AREA'] = None
                    save_data['TEMP_PRODUCT_GROUP'] = None

                # Save the record
                save_result = self._save_single_record(identifier, hierarchy_model, hierarchy_level, save_data)
                if save_result:
                    success_count += 1

                    # Handle inheritance
                    if inherit_to_children:
                        inherit_data = save_data.copy()
                        inherit_data['ASSESSMENT_STATUS'] = 'Inherited'
                        self._propagate_to_children(identifier, hierarchy_model, hierarchy_level, inherit_data)
                else:
                    # Track failure for transaction rollback
                    failed_items.append(identifier)
                    logger.warning(f"Failed to save identifier {identifier}")

                    # For batch operations, fail fast - raise exception to trigger rollback
                    if len(identifiers) > 1:
                        raise Exception(f"Save failed for identifier {identifier} - rolling back entire batch")
            
            # Log save operation
            if success_count > 0:
                logger.log_database_operation(
                    operation="SAVE_ASSESSMENT",
                    table=self.table_name,
                    identifier=', '.join(identifiers[:3]) + ('...' if len(identifiers) > 3 else ''),
                    success=True,
                    saved_count=success_count,
                    unchanged_count=unchanged_count,
                    hierarchy_level=hierarchy_level
                )

            # Return detailed results
            result = {
                'success': success_count > 0 and len(failed_items) == 0,
                'saved': success_count,
                'unchanged': unchanged_count,
                'failed': len(failed_items),
                'failed_items': failed_items,
                'total': len(identifiers),
                'success_count': success_count  # For backward compatibility
            }

            # Add field summary for delta mode
            if delta_mode and updated_fields_summary:
                result['updated_fields'] = updated_fields_summary[:5]  # Show first 5

            return result

        except Exception as e:
            logger.error(f"Save assessment data failed", exception=e, identifiers=identifiers[:3])
            st.error(f"Save failed: {str(e)}")
            return {'success': False, 'error': str(e)}

    def _compare_for_delta(self, new_data: Dict[str, Any], 
                       existing_data: pd.DataFrame) -> Dict[str, Any]:
        """Helper method to compare data for delta updates"""
        if existing_data.empty:
            return {
                'has_changes': True,
                'changes': new_data,
                'unchanged': []
            }
        
        existing_dict = existing_data.iloc[0].to_dict()
        changes = {}
        unchanged = []
        
        skip_fields = {'ASSESSMENT_DATE', 'ASSESSED_BY', 'LAST_MODIFIED', 
                    'MODIFIED_BY', 'HIERARCHY_MODEL', 'ASSESSMENT_STATUS',
                    'MODIFICATION_TYPE', 'identifiers', 'validation', 'kpi_data'}
        
        for field, new_value in new_data.items():
            if field in skip_fields:
                continue
            
            existing_value = existing_dict.get(field)
            new_norm = normalize_value(new_value)
            existing_norm = normalize_value(existing_value)
            
            # Compare normalized values
            if pd.isna(existing_norm) and pd.isna(new_norm):
                unchanged.append(field)
            elif pd.isna(existing_norm) or pd.isna(new_norm):
                changes[field] = new_norm
            elif str(new_norm) != str(existing_norm):
                changes[field] = new_norm
            else:
                unchanged.append(field)
        
        return {
            'has_changes': len(changes) > 0,
            'changes': changes,
            'unchanged': unchanged
        }

    def _log_delta_change(self, identifier: str, level: str, 
                        hierarchy_model: str, changes: Dict):
        """Log delta changes for audit trail"""
        try:
            query = f"""
            INSERT INTO {self.table_name.replace('T_CIRCULARITY_ASSESSMENTS', 'T_DELTA_LOG')}
            (IDENTIFIER, HIERARCHY_LEVEL, HIERARCHY_MODEL,
            CHANGED_FIELDS, CHANGE_TIMESTAMP, CHANGED_BY)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP(), ?)
            """
            
            self.session.sql(query, [
                identifier,
                level,
                hierarchy_model,
                json.dumps(list(changes.keys())),
                st.session_state.get('username', 'System')
            ]).collect()
        except Exception as e:
            import logging
            logging.error(f"Error logging audit trail for '{identifier}': {e}")
            # Don't fail the save operation if logging fails
            pass
    
    def _save_single_record(self, identifier: str,
                      hierarchy_model: str,
                      level: str,
                      data: Dict[str, Any]) -> bool:
        """Save a single assessment record"""
        try:
            # Fields that should NOT be saved to database (metadata only)
            skip_fields = {
                'assessment_type', 'assessment_identifiers', 'hierarchy_level',
                'identifiers', 'kpi_data', 'validation', 'hierarchy_model',
                'ASSESSMENT_DATE', 'ASSESSED_BY', 'LAST_MODIFIED', 'MODIFIED_BY',
                'excel_hierarchy_model', 'excel_hierarchy_level'
            }
            
            # Determine WHERE column
            if hierarchy_model == "Offering Tree (CID)":
                # CID columns from config don't have quotes, add them
                col_unquoted = self.cid_hierarchy.get(level)
                where_column = f'"{col_unquoted}"' if col_unquoted else None
            else:
                # GPID columns already have quotes
                where_column = self.gpid_hierarchy.get(level)
            
            # Build UPDATE
            set_clauses = []
            params = []
            
            for field, value in data.items():
                # Skip metadata and system fields
                if field in skip_fields:
                    continue
                
                # Ensure field name is uppercase if it should be
                if field.lower() == 'hierarchy_model':
                    field = 'HIERARCHY_MODEL'
                elif field.lower() == 'assessment_hierarchy_level':
                    field = 'ASSESSMENT_HIERARCHY_LEVEL'
                
                # Normalize and convert value
                normalized = normalize_value(value)
                
                # Convert datetime objects to strings
                if isinstance(normalized, datetime):
                    normalized = normalized.isoformat()
                # Convert dict/list to JSON string
                elif isinstance(normalized, (dict, list)):
                    normalized = json.dumps(normalized)
                
                if normalized is None:
                    set_clauses.append(f'"{field}" = NULL')
                else:
                    set_clauses.append(f'"{field}" = ?')
                    params.append(normalized)
            
            # If no fields to update, skip
            if not set_clauses:
                st.warning(f"No valid fields to update for {identifier}")
                return False
            
            # Add tracking fields (use UTC timestamp cast to TIMESTAMP_NTZ to match column type)
            set_clauses.extend([
                "\"ASSESSMENT_DATE\" = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ",
                '"ASSESSED_BY" = ?',
                "\"LAST_MODIFIED\" = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ",
                '"MODIFIED_BY" = ?'
            ])
            params.extend([
                st.session_state.get('username', 'System'),
                st.session_state.get('username', 'System')
            ])
            
            # Check if identifier source indicates manual entry (needs INSERT if not exists)
            is_manual_entry = data.get('IDENTIFIER_SOURCE') in ['MANUAL_ENTRY', 'EXCEL_IMPORT']

            if is_manual_entry:
                # Use MERGE for manual entries (INSERT if not exists, UPDATE if exists)
                # Build INSERT columns and values for new records
                insert_columns = [where_column, '"HIERARCHY_MODEL"']
                insert_values = ['?', '?']
                insert_params = [identifier, hierarchy_model]

                # Add all data fields to INSERT
                for field, value in data.items():
                    if field in skip_fields:
                        continue

                    # Normalize field name
                    if field.lower() == 'hierarchy_model':
                        field = 'HIERARCHY_MODEL'
                    elif field.lower() == 'assessment_hierarchy_level':
                        field = 'ASSESSMENT_HIERARCHY_LEVEL'

                    normalized = normalize_value(value)
                    if isinstance(normalized, datetime):
                        normalized = normalized.isoformat()
                    elif isinstance(normalized, (dict, list)):
                        normalized = json.dumps(normalized)

                    insert_columns.append(f'"{field}"')
                    if normalized is None:
                        insert_values.append('NULL')
                    else:
                        insert_values.append('?')
                        insert_params.append(normalized)

                # Add tracking fields to INSERT
                insert_columns.extend(['"ASSESSMENT_DATE"', '"ASSESSED_BY"', '"LAST_MODIFIED"', '"MODIFIED_BY"'])
                insert_values.extend(['CURRENT_TIMESTAMP()', '?', 'CURRENT_TIMESTAMP()', '?'])
                insert_params.extend([
                    st.session_state.get('username', 'System'),
                    st.session_state.get('username', 'System')
                ])

                # Build MERGE statement
                merge_query = f"""
                MERGE INTO {self.table_name} AS target
                USING (SELECT ? AS identifier) AS source
                ON target.{where_column} = source.identifier
                WHEN MATCHED THEN
                    UPDATE SET {', '.join(set_clauses)}
                WHEN NOT MATCHED THEN
                    INSERT ({', '.join(insert_columns)})
                    VALUES ({', '.join(insert_values)})
                """

                # Combine params: identifier for USING, update params, insert params
                merge_params = [identifier] + params + insert_params

                # DEBUG
                if hasattr(st, 'session_state') and st.session_state.get('effective_is_admin', False):
                    st.info(f"""
                    🔧 [DEBUG] MERGE statement for manual entry {identifier}:
                    - Using MERGE to INSERT if not exists
                    - TEMP_DIVISION in INSERT: {data.get('TEMP_DIVISION')}
                    """)

                result = self.session.sql(merge_query, merge_params).collect()

            else:
                # Use regular UPDATE for verified identifiers (skeleton record exists)
                params.append(identifier)

                update_query = f"""
                UPDATE {self.table_name}
                SET {', '.join(set_clauses)}
                WHERE {where_column} = ?
                """

                result = self.session.sql(update_query, params).collect()

            # DEBUG: Check result
            if hasattr(st, 'session_state') and st.session_state.get('effective_is_admin', False):
                st.success(f"""
                🔧 [DEBUG] Save completed for {identifier}:
                - Operation: {'MERGE (INSERT/UPDATE)' if is_manual_entry else 'UPDATE'}
                - Result: {len(result) if result else 0} rows affected
                """)

            return True
            
        except Exception as e:
            error_msg = str(e)
            st.error(f"Error saving {identifier}: {error_msg}")

            # Enhanced error logging for debugging field issues
            if "column" in error_msg.lower() or "field" in error_msg.lower():
                st.error("🔍 Database field mismatch detected!")
                st.write("**Fields being saved:**")
                for field, value in data.items():
                    if field not in skip_fields:
                        st.write(f"  - {field} = {type(value).__name__}")

            return False
    
    def _propagate_to_children(self, identifier: str,
                             hierarchy_model: str,
                             level: str,
                             data: Dict[str, Any]):
        """Propagate assessment to children"""
        
        # Get children
        if hierarchy_model == "Offering Tree (CID)":
            children = self._get_child_cids(identifier)
            # Use "CID" to match on the CID column (unique identifier)
            # Children can be at different levels (2-8), but all have unique CID identifiers
            child_level = "CID"
        else:
            children = self._get_child_gpids(identifier, level)
            child_level = "GP ID"
        
        if not children:
            return
        
        # Prepare inheritance data
        inherit_data = {
            'HIERARCHY_MODEL': hierarchy_model,
            'ASSESSMENT_STATUS': 'Inherited',
            'PARENT_ASSESSMENT_ID': f"{level}_{identifier}",
            'INHERITANCE_DATE': datetime.now()
        }
        
        # Copy KPI fields
        kpi_fields = ['KPI1_Design', 'KPI2_Sourcing', 'KPI3_Wastetolandfill',
                     'KPI4_PackagingandLogistics', 'KPI5_Efficiency', 
                     'KPI6_Lifetime', 'KPI7_Takeback', 'KPI8_Recycling',
                     'KPIs_fulfilled', 'KPI_Ratio']
        
        for field in kpi_fields:
            if field in data:
                inherit_data[field] = data[field]
        
        # Save to each child
        for child in children:
            self._save_single_record(child, hierarchy_model, child_level, inherit_data)
        
        st.info(f"📊 Assessment propagated to {len(children)} children")


    def save_pending_data(self, identifier: str, hierarchy_level: str, 
                     data: Dict[str, Any], hierarchy_model: str = "Product Line (GPID)",
                     file_path: str = None) -> int:
        """Save data in pending status for 4-eyes approval"""
        try:
            # Get Division based on hierarchy model
            division = None
            
            if hierarchy_model == "Offering Tree (CID)":
                # For CID, get division from unified table
                query = f"""
                SELECT DISTINCT "Division"
                FROM {self.table_name}
                WHERE "CID" = ? AND HIERARCHY_MODEL = 'Offering Tree (CID)'
                LIMIT 1
                """
                result = self.session.sql(query, [identifier]).to_pandas()
                if not result.empty:
                    division = result.iloc[0]['Division']
            else:
                # For GPID hierarchy
                # Handle Product Group code conversion
                if hierarchy_level == "Product Group" and identifier.isdigit() and len(identifier) == 4:
                    query = f"""
                    SELECT DISTINCT "Product Group", "Division"
                    FROM {self.rls_view}
                    WHERE "Product Group" LIKE ? || '%' AND HIERARCHY_MODEL = 'Product Line (GPID)'
                    LIMIT 1
                    """
                    result = self.session.sql(query, [identifier]).to_pandas()
                    if not result.empty:
                        identifier = result.iloc[0]['Product Group']
                        division = result.iloc[0]['Division']
                else:
                    column = self.gpid_hierarchy.get(hierarchy_level)
                    if column:
                        query = f"""
                        SELECT DISTINCT "Division"
                        FROM {self.rls_view}
                        WHERE {column} = ? AND HIERARCHY_MODEL = 'Product Line (GPID)'
                        LIMIT 1
                        """
                        result = self.session.sql(query, [identifier]).to_pandas()
                        if not result.empty:
                            division = result.iloc[0]['Division']
            
            # Clean data for saving
            skip_fields = {'assessment_type', 'assessment_identifiers', 'hierarchy_level',
                        'identifiers', 'kpi_data', 'validation', 'excel_hierarchy_model'}
            
            # Extract KPI data if nested
            if 'kpi_data' in data:
                clean_data = data['kpi_data'].copy()
            else:
                clean_data = {k: v for k, v in data.items() 
                            if v is not None and k not in skip_fields}
            
            # Add status fields
            clean_data['APPROVAL_STATUS'] = 'PENDING'
            clean_data['HIERARCHY_MODEL'] = hierarchy_model
            clean_data['ASSESSMENT_HIERARCHY_LEVEL'] = hierarchy_level
            
            # Save to main table with PENDING status
            success = self.save_assessment_data(
                [identifier],
                hierarchy_model,
                hierarchy_level,
                clean_data,
                inherit_to_children=False  # Don't inherit until approved
            )
            
            if success:
                # Calculate assessment for audit
                assessment_data = pd.DataFrame([clean_data])
                
                # Use assessment service from session state
                from streamlit import session_state as st_session
                assessment_service = st_session.get('assessment_service')
                
                if assessment_service:
                    assessment_results = assessment_service.calculate_assessment(
                        assessment_data,
                        hierarchy_level
                    )
                    
                    assessment_json = json.dumps(assessment_results)
                    
                    # Create audit record
                    audit_query = f"""
                    INSERT INTO {self.audit_table}
                    (UPLOADED_BY, STATUS, HIERARCHY_LEVEL, IDENTIFIER,
                    ROW_COUNT, FILE_PATH, DIVISION, ASSESSMENT_RESULTS, HIERARCHY_MODEL)
                    SELECT ?, 'PENDING', ?, ?, ?, ?, ?, PARSE_JSON(?), ?
                    """
                    
                    self.session.sql(audit_query, [
                        st.session_state.get('username', 'Unknown'),
                        hierarchy_level,
                        identifier,
                        1,
                        file_path or '',
                        division or 'Unknown',
                        assessment_json,
                        hierarchy_model
                    ]).collect()
                    
                    # Get the last inserted ID
                    result = self.session.sql(f"""
                        SELECT MAX(AUDIT_ID)
                        FROM {self.audit_table}
                        WHERE UPLOADED_BY = ?
                        AND HIERARCHY_LEVEL = ?
                        AND IDENTIFIER = ?
                    """, [
                        st.session_state.get('username', 'Unknown'),
                        hierarchy_level,
                        identifier
                    ]).collect()
                    
                    if result and result[0][0]:
                        return result[0][0]
            
            return None
            
        except Exception as e:
            st.error(f"Failed to save pending data: {str(e)}")
            return None
    
    # ============ CID-SPECIFIC METHODS ============
    
    def get_cid_hierarchy(self, cid: str) -> pd.DataFrame:
        """Get CID hierarchy information from dimension view"""
        query = f"""
        SELECT DISTINCT
            CID,
            CID_NODE_NAME AS "Product Name",
            CID_TREE_LEVEL AS "Tree Level",
            CID_LEVEL_1,
            CID_LEVEL_1_NAME,
            CID_LEVEL_2,
            CID_LEVEL_2_NAME,
            CID_LEVEL_3,
            CID_LEVEL_3_NAME,
            CID_LEVEL_4,
            CID_LEVEL_4_NAME,
            CID_LEVEL_5,
            CID_LEVEL_5_NAME,
            CID_LEVEL_6,
            CID_LEVEL_6_NAME,
            CID_LEVEL_7,
            CID_LEVEL_7_NAME,
            CID_LEVEL_8,
            CID_LEVEL_8_NAME,
            CID_DEPARTMENT AS "Division",
            CID_BUSINESS_UNIT AS "Business Unit"
        FROM {self.cid_dimension_view}
        WHERE CID = ?
        """

        try:
            return self.session.sql(query, [cid]).to_pandas()
        except Exception as e:
            st.error(f"Error getting CID hierarchy: {str(e)}")
            return pd.DataFrame()

    # Alias methods for backward compatibility
    def validate_cids(self, cid_list: List[str]) -> Dict[str, Any]:
        """Backward compatibility wrapper"""
        return self.validate_identifiers(cid_list, "Offering Tree (CID)")
    
    def save_cid_assessment(self, cid: str, data: Dict[str, Any], 
                           inherit_to_children: bool = False) -> bool:
        """Backward compatibility wrapper"""
        return self.save_assessment_data([cid], "Offering Tree (CID)", "CID", 
                                        data, inherit_to_children)
    
    def get_cid_assessments(self, cid: str = None) -> pd.DataFrame:
        """Get CID assessment data"""
        if cid:
            return self.get_data(cid, "CID", "Offering Tree (CID)")
        else:
            query = f"""
            SELECT * FROM {self.table_name}
            WHERE HIERARCHY_MODEL = 'Offering Tree (CID)'
            ORDER BY "CID_TREE_LEVEL", "CID"
            """
            return self.session.sql(query).to_pandas()
    

    # ============ CID HIERARCHY AUTO-DETECTION ============

    def detect_cid_hierarchy_level(self, identifier: str) -> Dict[str, Any]:
        """
        Auto-detect the hierarchy level of a CID identifier by checking which level it appears at

        Args:
            identifier: The identifier to detect (e.g., "9AAF636836" - CID code)

        Returns:
            {
                'detected_level': 'CID Level 1' | 'CID Level 2' | ... | 'CID Level 8',
                'confidence': 'high' | 'medium' | 'low',
                'tree_level': 1-8 (which level this CID is at in the tree),
                'description': 'Human readable description',
                'found': True/False
            }
        """
        try:
            identifier = str(identifier).strip()

            # Query dimension view for this CID
            # The CID column contains the actual CID identifier
            # CID_TREE_LEVEL tells us which level (1-8) this CID is at
            query = f"""
            SELECT
                CID,
                CID_TREE_LEVEL,
                CID_NODE_NAME,
                CID_LEVEL_1,
                CID_LEVEL_2,
                CID_LEVEL_3,
                CID_LEVEL_4,
                CID_LEVEL_5,
                CID_LEVEL_6,
                CID_LEVEL_7,
                CID_LEVEL_8,
                CID_LEVEL_1_NAME,
                CID_LEVEL_2_NAME,
                CID_LEVEL_3_NAME,
                CID_LEVEL_4_NAME,
                CID_LEVEL_5_NAME,
                CID_LEVEL_6_NAME,
                CID_LEVEL_7_NAME,
                CID_LEVEL_8_NAME
            FROM {self.cid_dimension_view}
            WHERE CID = ?
            LIMIT 1
            """

            result = self.session.sql(query, [identifier]).to_pandas()

            if result.empty:
                return {
                    'detected_level': None,
                    'confidence': 'low',
                    'tree_level': None,
                    'description': f"Identifier '{identifier}' not found in CID dimension",
                    'found': False
                }

            row = result.iloc[0]
            cid_value = str(identifier).strip()

            # Debug: Check if we're in admin mode
            try:
                import streamlit as st
                from config import is_current_user_admin
                is_admin = is_current_user_admin()
            except:
                is_admin = False

            # SIMPLE FIX: CID_TREE_LEVEL has off-by-one error (counts ROOT as level 1)
            # So: CID_TREE_LEVEL - 1 = actual CID level (1-8)
            # Example: CID_TREE_LEVEL=6 means CID Level 5
            tree_level_from_db = int(row['CID_TREE_LEVEL']) if pd.notna(row['CID_TREE_LEVEL']) else None

            if tree_level_from_db is None or tree_level_from_db < 2 or tree_level_from_db > 9:
                # Invalid tree level (must be 2-9 to map to CID Level 1-8)
                return {
                    'detected_level': None,
                    'confidence': 'low',
                    'tree_level': None,
                    'description': f"Invalid CID_TREE_LEVEL: {tree_level_from_db}",
                    'found': False
                }

            # Subtract 1 to get actual CID level
            actual_level = tree_level_from_db - 1
            detected_level = f"CID Level {actual_level}"

            # Get level description from CID_TREE_LEVELS mapping
            from config import CID_TREE_LEVELS
            level_description = CID_TREE_LEVELS.get(actual_level, f"Level {actual_level}")

            # Debug output for admin
            if is_admin:
                import streamlit as st
                with st.expander(f"🔧 [ADMIN DEBUG] CID Level Detection for {cid_value}", expanded=False):
                    st.write(f"**Searching for:** '{cid_value}'")
                    st.write(f"**CID_TREE_LEVEL from DB:** {tree_level_from_db}")
                    st.write(f"**Formula:** CID_TREE_LEVEL - 1 = {tree_level_from_db} - 1 = {actual_level}")
                    st.success(f"✅ **Detected Level:** {detected_level}")
                    st.caption(f"Level description: {level_description}")

                logger.info(f"✅ [CID DETECTION] CID '{cid_value}': CID_TREE_LEVEL={tree_level_from_db} → actual_level={actual_level} → {detected_level}")

            return {
                'detected_level': detected_level,
                'confidence': 'high',
                'tree_level': actual_level,
                'description': f"{level_description} level (Level {actual_level} of 8)",
                'found': True,
                'db_tree_level': tree_level_from_db  # For reference
            }

        except Exception as e:
            logger.error(f"Error detecting CID hierarchy level", exception=str(e), identifier=identifier)
            return {
                'detected_level': None,
                'confidence': 'low',
                'breadcrumb': None,
                'position': None,
                'description': f"Error during detection: {str(e)}",
                'found': False
            }

    def _parse_breadcrumb_for_identifier(self, identifier: str, breadcrumb: str) -> Dict[str, Any]:
        """
        Parse breadcrumb to find identifier position
        Breadcrumb format: "BU >> Dept >> 4243 Product Code >> 13082 Line 1 >> 23776 Line 2"
        """
        import re

        if not breadcrumb:
            return {
                'detected_level': None,
                'confidence': 'low',
                'breadcrumb': breadcrumb,
                'position': None,
                'description': 'No breadcrumb available',
                'found': False
            }

        # Split by >>
        segments = [s.strip() for s in breadcrumb.split('>>')]

        # Map position to level (0=BU, 1=Dept, 2=Product Group, 3=Line 1, etc.)
        level_map = {
            2: 'CID Product Group',
            3: 'CID Line 1',
            4: 'CID Line 2',
            5: 'CID Line 3'
        }

        # Search for identifier in segments
        for i, segment in enumerate(segments):
            # Extract numbers from segment (e.g., "4243 Product Code" -> "4243")
            numbers = re.findall(r'\b\d+\b', segment)
            if identifier in numbers:
                detected_level = level_map.get(i)
                if detected_level:
                    return {
                        'detected_level': detected_level,
                        'confidence': 'medium',
                        'breadcrumb': breadcrumb,
                        'position': i,
                        'description': f"Found in breadcrumb at position {i}",
                        'found': True
                    }

        return {
            'detected_level': None,
            'confidence': 'low',
            'breadcrumb': breadcrumb,
            'position': None,
            'description': f"Identifier '{identifier}' not found in breadcrumb",
            'found': False
        }