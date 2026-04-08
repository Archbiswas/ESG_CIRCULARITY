"""
Change Log Service for 4-eye Principle Implementation
Self-contained version to avoid import issues
"""

import streamlit as st
import pandas as pd
import json
import math
import numpy as np
from datetime import datetime
from typing import Dict, List, Any, Tuple
from SERVICES.logging_service import logger
from SERVICES.input_validation import InputValidator


def normalize_kpi_value(value):
    """
    Convert any KPI value representation to integer 0 or 1.

    Handles all possible representations:
    - Python bool: True/False
    - Integers: 0/1
    - Floats: 0.0/1.0
    - Strings: "true"/"false", "0"/"1", "Fulfilled"/"Not Fulfilled"

    Returns:
        int: 0 or 1, or None if value is None/unknown
    """
    if value is None:
        return None
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return 1 if value else 0
    if isinstance(value, str):
        value_lower = value.lower().strip()
        if value_lower in ('true', '1', '1.0', 'fulfilled', 'yes'):
            return 1
        if value_lower in ('false', '0', '0.0', 'not fulfilled', 'no'):
            return 0
    return None  # Unknown format


@st.cache_data(ttl=300, show_spinner=False)
def _get_change_summary_cached(
    change_log_table: str,
    assessments_rls: str,
    user_email: str,
    division: str,
    is_admin: bool,
    validator_business_area: str,
    _session  # Underscore prefix means "don't hash this parameter"
) -> Dict[str, int]:
    """
    Cached helper function for get_change_summary()
    TTL=300 seconds (5 minutes)

    Note: We pass session with underscore to avoid hashing issues
    """
    import pandas as pd

    # Build base queries with RLS filtering
    base_filter = f"""
    FROM {change_log_table} cl
    LEFT JOIN {assessments_rls} ass
        ON ((cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'GP ID' AND cl.IDENTIFIER = ass."GP ID")
        OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Group' AND cl.IDENTIFIER = ass."Product Group")
        OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Line 1' AND cl.IDENTIFIER = ass."Product Line 1 Code")
        OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Line 2' AND cl.IDENTIFIER = ass."Product Line 2 Code")
        OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Line 3' AND cl.IDENTIFIER = ass."Product Line 3 Code")
        OR (cl.HIERARCHY_MODEL = 'Offering Tree (CID)' AND cl.IDENTIFIER = ass."CID"))
    WHERE 1=1
    """

    # Add division access filtering for non-admin users
    if not is_admin:
        base_filter += """
    AND ass."Division" IS NOT NULL  -- Hide Unknown divisions for normal users
    AND ass."Division" IN (
        SELECT DIVISION
        FROM TABLE(RLS.ESG_APPLY_RLS('ESG_CIRCULARITY', 0, 2))
    )"""

    # Apply division or business area filter
    params = []
    if division:
        base_filter += " AND SPLIT_PART(ass.\"Division\", ' ', 1) = ?"
        params.append(division)
    elif not is_admin and validator_business_area and validator_business_area != 'All':
        if validator_business_area == 'PA':
            base_filter += " AND (ass.\"Division\" LIKE 'PA%' OR ass.\"Division\" LIKE 'IA%')"
        else:
            base_filter += f" AND ass.\"Division\" LIKE '{validator_business_area}%'"

    # Get field-level counts
    fields_query = f"""
    SELECT
        COUNT(CASE WHEN (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE) AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL) THEN 1 END) as pending_fields,
        COUNT(CASE WHEN cl.IS_VALIDATED = TRUE AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL) THEN 1 END) as approved_fields,
        COUNT(CASE WHEN cl.IS_VALIDATED = FALSE AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL) THEN 1 END) as rejected_fields,
        COUNT(CASE WHEN cl.IS_VALIDATED = TRUE AND cl.APPLIED_TO_MAIN = TRUE THEN 1 END) as applied_fields
    {base_filter}
    """

    # Get unique assessment counts
    assessments_query = f"""
    SELECT
        COUNT(DISTINCT CASE WHEN (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE) AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL) THEN cl.IDENTIFIER || '|' || cl.HIERARCHY_MODEL END) as pending_assessments,
        COUNT(DISTINCT CASE WHEN cl.IS_VALIDATED = TRUE AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL) THEN cl.IDENTIFIER || '|' || cl.HIERARCHY_MODEL END) as approved_assessments,
        COUNT(DISTINCT CASE WHEN cl.IS_VALIDATED = FALSE AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL) THEN cl.IDENTIFIER || '|' || cl.HIERARCHY_MODEL END) as rejected_assessments,
        COUNT(DISTINCT CASE WHEN cl.IS_VALIDATED = TRUE AND cl.APPLIED_TO_MAIN = TRUE THEN cl.IDENTIFIER || '|' || cl.HIERARCHY_MODEL END) as applied_assessments
    {base_filter}
    """

    if params:
        fields_result = _session.sql(fields_query, params).collect()
        assessments_result = _session.sql(assessments_query, params).collect()
    else:
        fields_result = _session.sql(fields_query).collect()
        assessments_result = _session.sql(assessments_query).collect()

    if fields_result and assessments_result:
        return {
            'pending': fields_result[0]['PENDING_FIELDS'] or 0,
            'approved': fields_result[0]['APPROVED_FIELDS'] or 0,
            'rejected': fields_result[0]['REJECTED_FIELDS'] or 0,
            'applied': fields_result[0]['APPLIED_FIELDS'] or 0,
            'pending_assessments': assessments_result[0]['PENDING_ASSESSMENTS'] or 0,
            'approved_assessments': assessments_result[0]['APPROVED_ASSESSMENTS'] or 0,
            'rejected_assessments': assessments_result[0]['REJECTED_ASSESSMENTS'] or 0,
            'applied_assessments': assessments_result[0]['APPLIED_ASSESSMENTS'] or 0
        }

    return {
        'pending': 0, 'approved': 0, 'rejected': 0, 'applied': 0,
        'pending_assessments': 0, 'approved_assessments': 0, 'rejected_assessments': 0, 'applied_assessments': 0
    }


class ChangeLogService:
    def __init__(self, session):
        """Initialize the change log service with database session"""
        self.session = session

        # Import database configuration from config
        from config import DATABASE_TABLES, DISPLAY_TIMEZONE
        self.change_log_table = DATABASE_TABLES["change_log"]
        self.assessments_rls = DATABASE_TABLES["assessments_rls"]
        self.assessment_table = DATABASE_TABLES["assessments"]
        self.timezone = DISPLAY_TIMEZONE

        # Cache admin list to avoid repeated database queries
        self._admin_list = None

    def _get_admin_list(self):
        """Get cached admin list (lazy load from database)"""
        if self._admin_list is None:
            from config import get_system_admins_from_db, SYSTEM_ADMINS
            self._admin_list = get_system_admins_from_db(self.session)
        return self._admin_list

    def _convert_to_json_serializable(self, value):
        """Convert numpy types to JSON-serializable types"""
        if value is None:
            return None
        elif isinstance(value, (np.integer, np.floating)):
            return value.item()  # Convert numpy types to Python native types
        elif isinstance(value, np.bool_):
            return bool(value)
        elif isinstance(value, np.ndarray):
            return value.tolist()
        elif isinstance(value, (dict, list)):
            return value  # These will be handled by json.dumps
        else:
            return value

    def add_change_to_log(self,
                          hierarchy_model: str,
                          hierarchy_level: str,
                          identifier: str,
                          field_updated: str,
                          old_value: Any,
                          new_value: Any,
                          user_comment: str,
                          assessment_type: str = "Direct",
                          file_path: str = None,
                          division: str = None,
                          source_identifier: str = None,
                          source_hierarchy_level: str = None,
                          batch_id: str = None) -> int:
        """Add change to log for validation"""
        try:
            # Validate user comment before processing
            is_valid, error_msg = InputValidator.validate_comment(user_comment, field_name="User Comment")
            if not is_valid:
                logger.warning(f"Invalid user comment rejected", error=error_msg, identifier=identifier)
                st.error(f"❌ {error_msg}")
                return None

            # Validate identifier
            is_valid, error_msg = InputValidator.validate_identifier(identifier, field_name="Identifier")
            if not is_valid:
                logger.warning(f"Invalid identifier rejected", error=error_msg, identifier=identifier)
                st.error(f"❌ {error_msg}")
                return None

            # Convert values to JSON-serializable types first
            old_value_converted = self._convert_to_json_serializable(old_value)
            new_value_converted = self._convert_to_json_serializable(new_value)

            # Convert values to JSON
            if isinstance(old_value_converted, (dict, list)):
                old_value_json = json.dumps(old_value_converted)
            else:
                old_value_json = json.dumps(old_value_converted) if old_value_converted is not None else 'null'

            if isinstance(new_value_converted, (dict, list)):
                new_value_json = json.dumps(new_value_converted)
            else:
                new_value_json = json.dumps(new_value_converted) if new_value_converted is not None else 'null'

            # Build INSERT with proper NULL handling for optional columns
            # Snowflake bind parameters convert Python None to string "None" instead of NULL
            # So we use NULLIF to convert empty string to NULL for optional fields
            query = f"""
            INSERT INTO {self.change_log_table}
            (USER_EMAIL, HIERARCHY_MODEL, HIERARCHY_LEVEL, IDENTIFIER,
             FIELD_UPDATED, OLD_VALUE, NEW_VALUE, USER_COMMENT,
             ASSESSMENT_TYPE, FILE_PATH, DIVISION, SOURCE_IDENTIFIER,
             SOURCE_HIERARCHY_LEVEL, BATCH_ID)
            SELECT ?, ?, ?, ?, ?,
                   PARSE_JSON(?), PARSE_JSON(?), ?,
                   ?,
                   NULLIF(?, ''),
                   NULLIF(?, ''),
                   NULLIF(?, ''),
                   NULLIF(?, ''),
                   NULLIF(?, '')
            """

            params = [
                st.session_state.get('username', 'Unknown'),
                hierarchy_model,
                hierarchy_level,
                identifier,
                field_updated,
                old_value_json,
                new_value_json,
                user_comment,
                assessment_type,
                file_path or '',
                division or '',
                source_identifier or '',
                source_hierarchy_level or '',
                batch_id or ''
            ]

            self.session.sql(query, params).collect()

            # Get the last inserted ID
            result = self.session.sql(f"""
                SELECT MAX(CHANGE_ID) as ID
                FROM {self.change_log_table}
                WHERE USER_EMAIL = ?
                AND IDENTIFIER = ?
                AND HIERARCHY_MODEL = ?
            """, [
                st.session_state.get('username', 'Unknown'),
                identifier,
                hierarchy_model
            ]).collect()

            if result and result[0]['ID']:
                change_id = result[0]['ID']
                logger.log_data_change(
                    change_type="PENDING",
                    identifier=identifier,
                    fields_changed=[field_updated],
                    change_id=change_id,
                    hierarchy_level=hierarchy_level
                )
                return change_id

            return None

        except Exception as e:
            logger.error(f"Failed to add change to log", exception=e, identifier=identifier, field=field_updated)
            st.error(f"Failed to add change to log: {str(e)}")
            return None

    def add_changes_batch(self, changes: List[Dict[str, Any]], progress_callback=None, chunk_size=5000) -> List[int]:
        """
        Batch insert multiple changelog entries using optimized Snowflake staging.

        Args:
            changes: List of dicts with keys:
                - hierarchy_model (str)
                - hierarchy_level (str)
                - identifier (str)
                - field_updated (str)
                - old_value (Any)
                - new_value (Any)
                - user_comment (str)
                - assessment_type (str, optional, defaults to "Direct")
                - file_path (str, optional)
                - division (str, optional)
                - source_identifier (str, optional)
                - source_hierarchy_level (str, optional)
                - batch_id (str, optional)
            progress_callback: Optional function(completed, total) to report progress
            chunk_size: Not used in new implementation (kept for API compatibility)

        Returns:
            List of change_ids for successfully inserted changes

        Performance: Uses write_pandas + INSERT...SELECT for ~50x faster inserts
        (147K rows in ~1-2 min instead of ~45 min)
        """
        if not changes:
            return []

        try:
            import time
            start_time = time.time()

            username = st.session_state.get('username', 'Unknown')

            # Prepare all rows for batch insert
            rows_to_insert = []

            for change in changes:
                # Validate user comment
                user_comment = change.get('user_comment', '')
                is_valid, error_msg = InputValidator.validate_comment(user_comment, field_name="User Comment")
                if not is_valid:
                    logger.warning(f"Invalid user comment rejected in batch",
                                 error=error_msg,
                                 identifier=change.get('identifier'))
                    continue

                # Validate identifier
                identifier = change.get('identifier', '')
                is_valid, error_msg = InputValidator.validate_identifier(identifier, field_name="Identifier")
                if not is_valid:
                    logger.warning(f"Invalid identifier rejected in batch",
                                 error=error_msg,
                                 identifier=identifier)
                    continue

                # Convert values to JSON-serializable types
                old_value = self._convert_to_json_serializable(change.get('old_value'))
                new_value = self._convert_to_json_serializable(change.get('new_value'))

                # Convert to JSON strings
                if isinstance(old_value, (dict, list)):
                    old_value_json = json.dumps(old_value)
                else:
                    old_value_json = json.dumps(old_value) if old_value is not None else 'null'

                if isinstance(new_value, (dict, list)):
                    new_value_json = json.dumps(new_value)
                else:
                    new_value_json = json.dumps(new_value) if new_value is not None else 'null'

                # Add to batch - use None for empty optional fields
                rows_to_insert.append({
                    'USER_EMAIL': username,
                    'HIERARCHY_MODEL': change.get('hierarchy_model'),
                    'HIERARCHY_LEVEL': change.get('hierarchy_level'),
                    'IDENTIFIER': identifier,
                    'FIELD_UPDATED': change.get('field_updated'),
                    'OLD_VALUE': old_value_json,
                    'NEW_VALUE': new_value_json,
                    'USER_COMMENT': user_comment,
                    'ASSESSMENT_TYPE': change.get('assessment_type', 'Direct'),
                    'FILE_PATH': change.get('file_path') or None,
                    'DIVISION': change.get('division') or None,
                    'SOURCE_IDENTIFIER': change.get('source_identifier') or None,
                    'SOURCE_HIERARCHY_LEVEL': change.get('source_hierarchy_level') or None,
                    'BATCH_ID': change.get('batch_id') or None
                })

            if not rows_to_insert:
                logger.warning("No valid changes to insert in batch")
                st.warning(f"🔧 [DEBUG] No valid changes after validation. Received {len(changes)}, validated 0")
                return []

            total_rows = len(rows_to_insert)

            # Debug output
            from config import is_current_user_admin
            is_admin = is_current_user_admin()
            if is_admin:
                st.write(f"🔧 [DEBUG BATCH INSERT] Using optimized staging method for {total_rows} rows")

            # Report initial progress
            if progress_callback:
                progress_callback(0, total_rows)

            # STEP 1: Create pandas DataFrame
            prep_start = time.time()
            df = pd.DataFrame(rows_to_insert)
            prep_time = time.time() - prep_start

            if is_admin:
                st.write(f"🔧 [DEBUG] DataFrame created in {prep_time:.2f}s")

            # Report progress - DataFrame ready (10%)
            if progress_callback:
                progress_callback(int(total_rows * 0.1), total_rows)

            # STEP 2: Write to temporary table using write_pandas (bulk optimized)
            temp_table_name = f"TEMP_CHANGELOG_STAGING_{int(time.time())}"
            upload_start = time.time()

            if is_admin:
                st.write(f"🔧 [DEBUG] Uploading to temp table {temp_table_name}...")

            # write_pandas creates the table and bulk loads data via internal staging
            self.session.write_pandas(
                df,
                temp_table_name,
                auto_create_table=True,
                overwrite=True,
                table_type="temporary"
            )

            upload_time = time.time() - upload_start
            if is_admin:
                st.write(f"🔧 [DEBUG] Upload complete in {upload_time:.2f}s ({total_rows/upload_time:.0f} rows/sec)")

            # Report progress - Upload complete (70%)
            if progress_callback:
                progress_callback(int(total_rows * 0.7), total_rows)

            # STEP 3: INSERT...SELECT from temp table to changelog with PARSE_JSON
            insert_start = time.time()

            insert_query = f"""
            INSERT INTO {self.change_log_table}
            (USER_EMAIL, HIERARCHY_MODEL, HIERARCHY_LEVEL, IDENTIFIER,
             FIELD_UPDATED, OLD_VALUE, NEW_VALUE, USER_COMMENT,
             ASSESSMENT_TYPE, FILE_PATH, DIVISION, SOURCE_IDENTIFIER,
             SOURCE_HIERARCHY_LEVEL, BATCH_ID)
            SELECT
                "USER_EMAIL",
                "HIERARCHY_MODEL",
                "HIERARCHY_LEVEL",
                "IDENTIFIER",
                "FIELD_UPDATED",
                PARSE_JSON("OLD_VALUE"),
                PARSE_JSON("NEW_VALUE"),
                "USER_COMMENT",
                "ASSESSMENT_TYPE",
                "FILE_PATH",
                "DIVISION",
                "SOURCE_IDENTIFIER",
                "SOURCE_HIERARCHY_LEVEL",
                "BATCH_ID"
            FROM {temp_table_name}
            """

            self.session.sql(insert_query).collect()
            insert_time = time.time() - insert_start

            if is_admin:
                st.write(f"🔧 [DEBUG] INSERT...SELECT complete in {insert_time:.2f}s")

            # Report progress - Insert complete (95%)
            if progress_callback:
                progress_callback(int(total_rows * 0.95), total_rows)

            # STEP 4: Clean up temp table (optional, it's temporary anyway)
            try:
                self.session.sql(f"DROP TABLE IF EXISTS {temp_table_name}").collect()
            except Exception:
                pass  # Temp table will be auto-dropped at session end

            # Final progress
            if progress_callback:
                progress_callback(total_rows, total_rows)

            total_time = time.time() - start_time
            logger.info(f"Batch inserted {total_rows} changes to changelog in {total_time:.1f}s using staging method")

            if is_admin:
                st.write(f"🔧 [DEBUG] Total time: {total_time:.1f}s ({total_rows/total_time:.0f} rows/sec)")
                st.write(f"🔧 [DEBUG] Breakdown: prep={prep_time:.1f}s, upload={upload_time:.1f}s, insert={insert_time:.1f}s")

            return [total_rows]

        except Exception as e:
            logger.error(f"Failed to batch insert changes to log",
                        exception=e,
                        change_count=len(changes))
            st.error(f"❌ Failed to batch insert changes: {str(e)}")
            st.error(f"❌ Exception type: {type(e).__name__}")

            # Show more details for debugging
            import traceback
            st.error(f"❌ Full traceback:\n{traceback.format_exc()}")
            return []

    def delete_pending_change(self, change_id: int) -> bool:
        """Delete pending change from log"""
        try:
            # Convert to Python int if it's a numpy type
            change_id_int = int(change_id)

            query = f"""
            DELETE FROM {self.change_log_table}
            WHERE CHANGE_ID = {change_id_int}
            AND IS_VALIDATED IS NULL
            AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
            """
            self.session.sql(query).collect()

            # Commit the transaction to ensure delete is persisted
            self.session.sql("COMMIT").collect()

            logger.info(f"Deleted pending change {change_id_int}")
            return True
        except Exception as e:
            logger.error(f"Failed to delete pending change {change_id}", exception=e)
            st.error(f"Failed to delete pending change: {str(e)}")
            return False

    def delete_pending_changes_batch(self, change_ids: List[int]) -> bool:
        """
        Delete multiple pending changes in a single query (20x faster than one-by-one)

        Args:
            change_ids: List of change IDs to delete

        Returns:
            True if successful, False otherwise
        """
        if not change_ids:
            return True  # Nothing to delete

        try:
            # Convert all to Python ints
            change_ids_int = [int(cid) for cid in change_ids]

            # Build WHERE IN clause
            ids_list = ','.join(str(cid) for cid in change_ids_int)

            query = f"""
            DELETE FROM {self.change_log_table}
            WHERE CHANGE_ID IN ({ids_list})
            AND IS_VALIDATED IS NULL
            AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
            """
            result = self.session.sql(query).collect()

            # Commit the transaction
            self.session.sql("COMMIT").collect()

            logger.info(f"Batch deleted {len(change_ids_int)} pending changes")
            return True
        except Exception as e:
            logger.error(f"Failed to batch delete pending changes",
                        exception=e,
                        change_count=len(change_ids))
            st.error(f"Failed to batch delete changes: {str(e)}")
            return False

    def get_change_summary(self, user_email: str = None, division: str = None, is_admin: bool = False) -> Dict[str, int]:
        """Get summary statistics of changes with RLS filtering applied (CACHED for 5 minutes)

        Args:
            user_email: Email of the user (for RLS filtering)
            division: Specific division to filter by (optional)
            is_admin: Whether the user is an admin (bypasses some filters)
        """
        try:
            import pandas as pd

            # Get validator's business area and division if specified
            # IMPORTANT: Validators can have multiple divisions (e.g., IAPI + PAPI)
            validator_business_area = None
            validator_divisions = []

            if user_email and not is_admin:
                approver_query = """
                SELECT BUSINESS_AREA, DIVISION
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
                WHERE UPPER(APPROVER_EMAIL) = UPPER(?)
                AND IS_ACTIVE = TRUE
                """
                approver_df = self.session.sql(approver_query, [user_email]).to_pandas()
                if not approver_df.empty:
                    # Collect ALL divisions the validator has access to
                    validator_divisions = approver_df['DIVISION'].dropna().tolist()
                    validator_divisions = [d for d in validator_divisions if d and d != 'All']

                    # If validator has 'All' access for any BA, don't restrict by division
                    has_all_access = (approver_df['DIVISION'] == 'All').any()

                    # Set business area from first row (for backward compatibility)
                    validator_business_area = approver_df.iloc[0].get('BUSINESS_AREA')

                    # Only apply single division filter if validator has exactly one division
                    if not has_all_access and not division and len(validator_divisions) == 1:
                        division = validator_divisions[0]
                    # Otherwise: Multiple divisions or 'All' - don't restrict, let RLS handle it

            # Call cached helper function (TTL=5 minutes)
            return _get_change_summary_cached(
                self.change_log_table,
                self.assessments_rls,
                user_email or '',
                division or '',
                is_admin,
                validator_business_area or '',
                self.session
            )

        except Exception as e:
            st.error(f"Error getting change summary: {str(e)}")
            return {
                'pending': 0, 'approved': 0, 'rejected': 0, 'applied': 0,
                'pending_assessments': 0, 'approved_assessments': 0, 'rejected_assessments': 0, 'applied_assessments': 0
            }

    def is_user_validator(self, user_email: str) -> bool:
        """Check if user has validator permissions"""
        try:
            # First check database table
            query = """
            SELECT COUNT(*) as CNT
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
            WHERE UPPER(APPROVER_EMAIL) = UPPER(?)
            AND IS_ACTIVE = TRUE
            """
            result = self.session.sql(query, [user_email]).to_pandas()

            if not result.empty and result.iloc[0]['CNT'] > 0:
                return True

            # Fallback to config for admins (admins are always validators)
            admins = self._get_admin_list()
            return user_email.lower() in admins

        except Exception as e:
            logger.error(f"Error checking validator status: {e}")
            # Emergency fallback: only admins are validators if database check fails
            try:
                admins = self._get_admin_list()
                return user_email.lower() in admins
            except Exception as config_error:
                logger.error(f"Could not load admin list: {config_error}")
                return False

    def get_user_permissions(self, user_email: str) -> Dict[str, Any]:
        """
        Get user's validation permissions (FAST - no heavy queries)
        Only checks T_CIRCULARITY_APPROVERS table for permissions
        Does NOT query divisions with pending changes
        """
        try:
            admins = self._get_admin_list()
            is_admin = user_email.lower() in admins

            # Check validator status and get division access from database
            approver_query = """
            SELECT
                APPROVER_EMAIL,
                APPROVER_NAME,
                BUSINESS_AREA,
                DIVISION,
                IS_ACTIVE
            FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
            WHERE UPPER(APPROVER_EMAIL) = UPPER(?)
            AND IS_ACTIVE = TRUE
            """
            approver_df = self.session.sql(approver_query, [user_email]).to_pandas()

            is_validator = not approver_df.empty or is_admin

            # Get allowed divisions for this validator
            allowed_divisions = []
            business_area = None
            if not approver_df.empty:
                # NEW: Handle multiple rows (composite primary key allows multiple divisions per email)
                # Each row represents one division assignment for the user

                # Get business area from first row (should be consistent across rows)
                business_area = approver_df.iloc[0].get('BUSINESS_AREA')

                # Collect ALL divisions from ALL rows
                all_divisions = []
                has_all_access = False

                for _, row in approver_df.iterrows():
                    division = row.get('DIVISION')

                    if pd.notna(division) and division:
                        if division == 'All':
                            # If ANY row has 'All', user has access to all divisions
                            has_all_access = True
                            break
                        else:
                            # Add specific division to list
                            all_divisions.append(division)

                if has_all_access:
                    allowed_divisions = ['All']
                elif all_divisions:
                    # Remove duplicates and sort
                    allowed_divisions = sorted(list(set(all_divisions)))
                # If DIVISION is NULL in all rows, validator sees all divisions in their BUSINESS_AREA via RLS
                # This is MORE RESTRICTIVE than RLS (which may grant broader access)

            return {
                'is_admin': is_admin,
                'is_validator': is_validator,
                'can_validate': is_validator or is_admin,
                'access_level': 'System Admin' if is_admin else 'Validator' if is_validator else 'Read Only',
                'business_area': business_area if business_area else ('All' if is_admin else None),
                'allowed_divisions': allowed_divisions if allowed_divisions else (['All'] if is_admin else [])
            }

        except Exception as e:
            st.error(f"Error getting user permissions: {str(e)}")
            return {
                'is_admin': False,
                'is_validator': False,
                'can_validate': False,
                'access_level': 'Unknown',
                'business_area': None,
                'allowed_divisions': []
            }

    def get_divisions_with_pending(self, user_email: str, user_permissions: Dict[str, Any]) -> Dict[str, Any]:
        """
        Get divisions with pending changes using two-query approach for performance

        Strategy:
        1. Query all divisions user has RLS access to (FAST - simple query on assessments)
        2. Filter to only divisions with pending changes (FAST - simple IN clause)

        This avoids the slow 14-OR-condition JOIN and RLS view overhead.

        Args:
            user_email: User email for filtering
            user_permissions: Result from get_user_permissions() containing access scope
        """
        try:
            is_admin = user_permissions.get('is_admin', False)
            is_validator = user_permissions.get('is_validator', False)
            business_area = user_permissions.get('business_area')
            allowed_divisions = user_permissions.get('allowed_divisions', [])

            # STEP 1: Get all divisions user has RLS access to (FAST - no JOIN)
            accessible_divisions_query = f"""
            SELECT DISTINCT LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4) as DIVISION
            FROM {self.assessment_table}
            WHERE COALESCE(TEMP_DIVISION, "Division") IS NOT NULL
              AND TRIM(COALESCE(TEMP_DIVISION, "Division")) != ''"""

            # Add RLS filtering for non-admin users
            if not is_admin:
                accessible_divisions_query += """
              AND "Division" IS NOT NULL
              AND SPLIT_PART("Division", ' ', 1) IN (
                  SELECT DIVISION
                  FROM TABLE(RLS.ESG_APPLY_RLS('ESG_CIRCULARITY', 0, 2))
              )"""

                # Restrict by specific division OR business area
                if allowed_divisions and allowed_divisions != ['All']:
                    # Specific division(s) specified - use exact match
                    division_list = "', '".join(allowed_divisions)
                    accessible_divisions_query += f"""
              AND LEFT(TRIM("Division"), 4) IN ('{division_list}')"""
                elif business_area and business_area != 'All':
                    # Filter by business area prefix
                    if business_area == 'PA':
                        accessible_divisions_query += """
              AND (LEFT(TRIM("Division"), 2) IN ('PA', 'IA'))"""
                    else:
                        accessible_divisions_query += f"""
              AND LEFT(TRIM("Division"), 2) = '{business_area}'"""

            accessible_divisions_query += " ORDER BY DIVISION"

            accessible_divisions_df = self.session.sql(accessible_divisions_query).to_pandas()

            if accessible_divisions_df.empty:
                return {
                    'divisions_with_pending': [],
                    'total_pending': 0
                }

            # STEP 2: Filter to only divisions with pending changes (FAST - simple IN clause)
            accessible_division_list = "', '".join(accessible_divisions_df['DIVISION'].tolist())

            # Use proper 3-way join on HIERARCHY_MODEL, HIERARCHY_LEVEL, and IDENTIFIER
            # Performance optimized: Instead of unpivoting dimensions (25M rows),
            # get unique pending identifiers first, then lookup with OR conditions
            divisions_with_pending_query = f"""
            WITH pending_identifiers AS (
                -- Get unique identifier/hierarchy combinations from changelog (small set)
                SELECT DISTINCT
                    IDENTIFIER,
                    HIERARCHY_MODEL
                FROM {self.change_log_table}
                WHERE IS_VALIDATED IS NULL
                  AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
            ),
            cid_divisions AS (
                -- Lookup divisions for CID identifiers using OR conditions (no unpivot)
                SELECT DISTINCT
                    pi.IDENTIFIER,
                    LEFT(TRIM(cd.CID_DEPARTMENT), 4) AS DIVISION
                FROM pending_identifiers pi
                INNER JOIN PERSISTENT_CIRCULARITY.V_CID_DIMENSION cd
                    ON pi.HIERARCHY_MODEL = 'Offering Tree (CID)'
                    AND (cd.CID = pi.IDENTIFIER
                      OR cd.CID_LEVEL_1 = pi.IDENTIFIER
                      OR cd.CID_LEVEL_2 = pi.IDENTIFIER
                      OR cd.CID_LEVEL_3 = pi.IDENTIFIER
                      OR cd.CID_LEVEL_4 = pi.IDENTIFIER
                      OR cd.CID_LEVEL_5 = pi.IDENTIFIER
                      OR cd.CID_LEVEL_6 = pi.IDENTIFIER
                      OR cd.CID_LEVEL_7 = pi.IDENTIFIER
                      OR cd.CID_LEVEL_8 = pi.IDENTIFIER)
            ),
            gpid_divisions AS (
                -- Lookup divisions for GPID identifiers using OR conditions (no unpivot)
                SELECT DISTINCT
                    pi.IDENTIFIER,
                    LEFT(TRIM(gd.DIVISION), 4) AS DIVISION
                FROM pending_identifiers pi
                INNER JOIN PERSISTENT_CIRCULARITY.V_GPID_DIMENSION gd
                    ON pi.HIERARCHY_MODEL = 'Product Line (GPID)'
                    AND (gd.GP_ID = pi.IDENTIFIER
                      OR gd.PRODUCT_GROUP = pi.IDENTIFIER
                      OR gd.PL1_CODE = pi.IDENTIFIER
                      OR gd.PL2_CODE = pi.IDENTIFIER
                      OR gd.PL3_CODE = pi.IDENTIFIER)
            ),
            ass_keys AS (
                -- Unpivot assessment table to normalized structure for equi-join
                -- GPID hierarchy (5 levels)
                SELECT 'Product Line (GPID)' AS HIERARCHY_MODEL, 'GP ID' AS HIERARCHY_LEVEL,
                       "GP ID" AS IDENTIFIER, LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4) AS DIVISION
                FROM {self.assessment_table} WHERE "GP ID" IS NOT NULL
                UNION ALL
                SELECT 'Product Line (GPID)', 'Product Group',
                       "Product Group", LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE "Product Group" IS NOT NULL
                UNION ALL
                SELECT 'Product Line (GPID)', 'Product Line 1',
                       "Product Line 1 Code", LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE "Product Line 1 Code" IS NOT NULL
                UNION ALL
                SELECT 'Product Line (GPID)', 'Product Line 2',
                       "Product Line 2 Code", LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE "Product Line 2 Code" IS NOT NULL
                UNION ALL
                SELECT 'Product Line (GPID)', 'Product Line 3',
                       "Product Line 3 Code", LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE "Product Line 3 Code" IS NOT NULL
                UNION ALL
                -- CID hierarchy (9 rows: CID itself + 8 levels)
                SELECT 'Offering Tree (CID)', 'CID',
                       "CID", LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE "CID" IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 1',
                       CID_LEVEL_1, LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE CID_LEVEL_1 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 2',
                       CID_LEVEL_2, LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE CID_LEVEL_2 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 3',
                       CID_LEVEL_3, LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE CID_LEVEL_3 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 4',
                       CID_LEVEL_4, LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE CID_LEVEL_4 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 5',
                       CID_LEVEL_5, LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE CID_LEVEL_5 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 6',
                       CID_LEVEL_6, LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE CID_LEVEL_6 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 7',
                       CID_LEVEL_7, LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE CID_LEVEL_7 IS NOT NULL
                UNION ALL
                SELECT 'Offering Tree (CID)', 'CID Level 8',
                       CID_LEVEL_8, LEFT(TRIM(COALESCE(TEMP_DIVISION, "Division")), 4)
                FROM {self.assessment_table} WHERE CID_LEVEL_8 IS NOT NULL
            )
            SELECT DISTINCT COALESCE(
                ak.DIVISION,
                cid_divisions.DIVISION,
                gpid_divisions.DIVISION
            ) AS DIVISION
            FROM {self.change_log_table} cl
            LEFT JOIN ass_keys ak
                ON  cl.HIERARCHY_MODEL = ak.HIERARCHY_MODEL
                AND cl.HIERARCHY_LEVEL = ak.HIERARCHY_LEVEL
                AND cl.IDENTIFIER = ak.IDENTIFIER
            LEFT JOIN cid_divisions
                ON  cl.IDENTIFIER = cid_divisions.IDENTIFIER
            LEFT JOIN gpid_divisions
                ON  cl.IDENTIFIER = gpid_divisions.IDENTIFIER
            WHERE (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE)
              AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
              AND COALESCE(
                  ak.DIVISION,
                  cid_divisions.DIVISION,
                  gpid_divisions.DIVISION
              ) IN ('{accessible_division_list}')
            ORDER BY DIVISION
            """

            divisions_df = self.session.sql(divisions_with_pending_query).to_pandas()

            # Add PENDING_COUNT = 1 for each division (UI compatibility)
            # Actual counts come from get_change_summary() which is cached
            if not divisions_df.empty:
                divisions_df['PENDING_COUNT'] = 1  # Placeholder - actual counts in change_summary

            # If allowed_divisions is empty but validator has business area access,
            # populate with actual divisions they can validate based on RLS
            if not allowed_divisions and business_area and business_area != 'All' and is_validator and not is_admin:
                # Query all divisions user has access to via RLS that match their business area
                accessible_divisions_query = """
                SELECT DISTINCT SPLIT_PART("Division", ' ', 1) as DIVISION
                FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
                WHERE "Division" IS NOT NULL
                """
                if business_area == 'PA':
                    accessible_divisions_query += " AND (\"Division\" LIKE 'PA%' OR \"Division\" LIKE 'IA%')"
                else:
                    accessible_divisions_query += f" AND \"Division\" LIKE '{business_area}%'"

                accessible_divisions_query += " ORDER BY DIVISION"

                accessible_df = self.session.sql(accessible_divisions_query).to_pandas()
                if not accessible_df.empty:
                    # Update the user_permissions dict with discovered divisions
                    user_permissions['allowed_divisions'] = accessible_df['DIVISION'].tolist()

            return {
                'divisions_with_pending': divisions_df.to_dict('records') if not divisions_df.empty else [],
                'total_pending': divisions_df['PENDING_COUNT'].sum() if not divisions_df.empty else 0
            }

        except Exception as e:
            st.error(f"Error getting divisions with pending changes: {str(e)}")
            return {
                'divisions_with_pending': [],
                'total_pending': 0
            }

    def get_items_pending_validation_fast(self, division: str = None, user_email: str = None, limit: int = None, sort_oldest_first: bool = False) -> pd.DataFrame:
        """
        FAST lightweight query - Get items with pending changes WITHOUT score calculation
        ~90% faster than full query - use for initial list display

        Args:
            division: Filter by specific division (None for all)
            user_email: User email for RLS filtering and validator access control
            limit: Maximum number of items to return (None for all)
            sort_oldest_first: If True, sort by oldest first (ASC), else newest first (DESC)
        """
        try:
            admins = self._get_admin_list()
            is_admin = user_email and user_email.lower() in admins

            # Get validator's business area/division restrictions (if not admin)
            # IMPORTANT: Validators can have multiple divisions (e.g., IAPI + PAPI)
            validator_business_area = None
            validator_divisions = []
            if not is_admin and user_email:
                approver_query = """
                SELECT BUSINESS_AREA, DIVISION
                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_APPROVERS
                WHERE UPPER(APPROVER_EMAIL) = UPPER(?)
                AND IS_ACTIVE = TRUE
                """
                approver_df = self.session.sql(approver_query, [user_email]).to_pandas()
                if not approver_df.empty:
                    # Collect ALL divisions the validator has access to
                    validator_divisions = approver_df['DIVISION'].dropna().tolist()
                    # Remove 'All' from list if present
                    validator_divisions = [d for d in validator_divisions if d and d != 'All']

                    # If validator has 'All' access for any BA, don't restrict by division
                    has_all_access = (approver_df['DIVISION'] == 'All').any()

                    # Set business area from first row (for backward compatibility with PA special case)
                    validator_business_area = approver_df.iloc[0].get('BUSINESS_AREA')

                    # Only apply single division filter if:
                    # 1. No 'All' access, AND
                    # 2. User provided explicit division filter, AND
                    # 3. That division is in validator's access list
                    if not has_all_access and division and division in validator_divisions:
                        # Keep user's explicit division filter
                        pass
                    elif not has_all_access and not division and len(validator_divisions) == 1:
                        # Single division access without explicit filter - use that division
                        division = validator_divisions[0]
                    # Otherwise: Multiple divisions or 'All' - don't restrict by specific division
                    # RLS filtering will handle access control

            # OPTIMIZED QUERY - CTE-based approach with pre-filtering
            # Performance: 5-10x faster by pre-filtering divisions and using equi-joins instead of OR conditions

            # Build division filter for ass_base CTE
            division_filter_clause = ""
            params = []

            if division:
                # Specific division filter
                division_filter_clause = "AND (SPLIT_PART(COALESCE(TEMP_DIVISION, \"Division\"), ' ', 1) = ? OR SPLIT_PART(COALESCE(TEMP_DIVISION, \"Division\"), ' ', 1) = ?)"
                params.extend([division, division])
            elif not is_admin and validator_business_area and validator_business_area != 'All':
                # Business area filter for validators
                if validator_business_area == 'PA':
                    division_filter_clause = "AND (COALESCE(TEMP_DIVISION, \"Division\") LIKE 'PA%' OR COALESCE(TEMP_DIVISION, \"Division\") LIKE 'IA%')"
                else:
                    division_filter_clause = f"AND COALESCE(TEMP_DIVISION, \"Division\") LIKE '{validator_business_area}%'"

            # Build RLS filter for non-admin users
            rls_filter_clause = ""
            if not is_admin:
                rls_filter_clause = """
                AND (TEMP_DIVISION IS NOT NULL OR "Division" IS NOT NULL)
                AND (SPLIT_PART(TEMP_DIVISION, ' ', 1) IN (
                    SELECT DIVISION FROM TABLE(RLS.ESG_APPLY_RLS('ESG_CIRCULARITY', 0, 2))
                ) OR SPLIT_PART("Division", ' ', 1) IN (
                    SELECT DIVISION FROM TABLE(RLS.ESG_APPLY_RLS('ESG_CIRCULARITY', 0, 2))
                ))"""

            query = f"""
            WITH cl_base AS (
              -- Changelog items pending validation
              SELECT
                  HIERARCHY_MODEL,
                  HIERARCHY_LEVEL,
                  IDENTIFIER,
                  CHANGE_TIMESTAMP,
                  USER_EMAIL,
                  FILE_PATH,
                  ASSESSMENT_TYPE,
                  DIVISION
              FROM {self.change_log_table}
              WHERE IS_VALIDATED IS NULL
                AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
            ),
            ass_base AS (
              -- Pre-filter assessments by division AND RLS (HUGE performance win)
              SELECT
                  "GP ID",
                  "Product Group",
                  "Product Line 1 Code",
                  "Product Line 2 Code",
                  "Product Line 3 Code",
                  "CID",
                  CID_LEVEL_1,
                  CID_LEVEL_2,
                  CID_LEVEL_3,
                  CID_LEVEL_4,
                  CID_LEVEL_5,
                  CID_LEVEL_6,
                  CID_LEVEL_7,
                  CID_LEVEL_8,
                  SPLIT_PART(COALESCE(TEMP_DIVISION, "Division"), ' ', 1) AS DIVISION_ROOT,
                  COALESCE("KPI_Ratio", 0) AS KPI_RATIO
              FROM {self.assessments_rls}
              WHERE 1=1
                {division_filter_clause}
                {rls_filter_clause}
            ),
            pending_identifiers AS (
              -- Get unique identifier/hierarchy combinations from changelog (small set)
              -- Performance optimization: Only query dimensions for identifiers that need validation
              SELECT DISTINCT
                  IDENTIFIER,
                  HIERARCHY_MODEL
              FROM cl_base
            ),
            cid_divisions AS (
              -- Lookup divisions for CID identifiers using OR conditions (no unpivot)
              SELECT DISTINCT
                  pi.IDENTIFIER,
                  SPLIT_PART(cd.CID_DEPARTMENT, ' ', 1) AS DIVISION_ROOT
              FROM pending_identifiers pi
              INNER JOIN PERSISTENT_CIRCULARITY.V_CID_DIMENSION cd
                  ON pi.HIERARCHY_MODEL = 'Offering Tree (CID)'
                  AND (cd.CID = pi.IDENTIFIER
                    OR cd.CID_LEVEL_1 = pi.IDENTIFIER
                    OR cd.CID_LEVEL_2 = pi.IDENTIFIER
                    OR cd.CID_LEVEL_3 = pi.IDENTIFIER
                    OR cd.CID_LEVEL_4 = pi.IDENTIFIER
                    OR cd.CID_LEVEL_5 = pi.IDENTIFIER
                    OR cd.CID_LEVEL_6 = pi.IDENTIFIER
                    OR cd.CID_LEVEL_7 = pi.IDENTIFIER
                    OR cd.CID_LEVEL_8 = pi.IDENTIFIER)
            ),
            gpid_divisions AS (
              -- Lookup divisions for GPID identifiers using OR conditions (no unpivot)
              SELECT DISTINCT
                  pi.IDENTIFIER,
                  SPLIT_PART(gd.DIVISION, ' ', 1) AS DIVISION_ROOT
              FROM pending_identifiers pi
              INNER JOIN PERSISTENT_CIRCULARITY.V_GPID_DIMENSION gd
                  ON pi.HIERARCHY_MODEL = 'Product Line (GPID)'
                  AND (gd.GP_ID = pi.IDENTIFIER
                    OR gd.PRODUCT_GROUP = pi.IDENTIFIER
                    OR gd.PL1_CODE = pi.IDENTIFIER
                    OR gd.PL2_CODE = pi.IDENTIFIER
                    OR gd.PL3_CODE = pi.IDENTIFIER)
            ),
            ass_keys AS (
              -- Unpivot to normalized structure for efficient equi-join
              -- GPID hierarchy (5 levels)
              SELECT 'Product Line (GPID)' AS HIERARCHY_MODEL, 'GP ID' AS HIERARCHY_LEVEL,
                     "GP ID" AS IDENTIFIER, DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE "GP ID" IS NOT NULL
              UNION ALL
              SELECT 'Product Line (GPID)', 'Product Group',
                     "Product Group", DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE "Product Group" IS NOT NULL
              UNION ALL
              SELECT 'Product Line (GPID)', 'Product Line 1',
                     "Product Line 1 Code", DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE "Product Line 1 Code" IS NOT NULL
              UNION ALL
              SELECT 'Product Line (GPID)', 'Product Line 2',
                     "Product Line 2 Code", DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE "Product Line 2 Code" IS NOT NULL
              UNION ALL
              SELECT 'Product Line (GPID)', 'Product Line 3',
                     "Product Line 3 Code", DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE "Product Line 3 Code" IS NOT NULL
              UNION ALL
              -- CID hierarchy (9 rows: CID itself + 8 levels)
              SELECT 'Offering Tree (CID)', 'CID',
                     "CID", DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE "CID" IS NOT NULL
              UNION ALL
              SELECT 'Offering Tree (CID)', 'CID Level 1',
                     CID_LEVEL_1, DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE CID_LEVEL_1 IS NOT NULL
              UNION ALL
              SELECT 'Offering Tree (CID)', 'CID Level 2',
                     CID_LEVEL_2, DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE CID_LEVEL_2 IS NOT NULL
              UNION ALL
              SELECT 'Offering Tree (CID)', 'CID Level 3',
                     CID_LEVEL_3, DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE CID_LEVEL_3 IS NOT NULL
              UNION ALL
              SELECT 'Offering Tree (CID)', 'CID Level 4',
                     CID_LEVEL_4, DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE CID_LEVEL_4 IS NOT NULL
              UNION ALL
              SELECT 'Offering Tree (CID)', 'CID Level 5',
                     CID_LEVEL_5, DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE CID_LEVEL_5 IS NOT NULL
              UNION ALL
              SELECT 'Offering Tree (CID)', 'CID Level 6',
                     CID_LEVEL_6, DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE CID_LEVEL_6 IS NOT NULL
              UNION ALL
              SELECT 'Offering Tree (CID)', 'CID Level 7',
                     CID_LEVEL_7, DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE CID_LEVEL_7 IS NOT NULL
              UNION ALL
              SELECT 'Offering Tree (CID)', 'CID Level 8',
                     CID_LEVEL_8, DIVISION_ROOT, KPI_RATIO
              FROM ass_base WHERE CID_LEVEL_8 IS NOT NULL
            )
            SELECT
                cl.IDENTIFIER,
                cl.HIERARCHY_MODEL,
                cl.HIERARCHY_LEVEL,
                COALESCE(
                    NULLIF(SPLIT_PART(MAX(cl.DIVISION), ' ', 1), ''),
                    MAX(ak.DIVISION_ROOT),
                    MAX(cid_divisions.DIVISION_ROOT),
                    MAX(gpid_divisions.DIVISION_ROOT),
                    'Unknown'
                ) AS DIVISION,
                COUNT(*) AS PENDING_CHANGES,
                CONVERT_TIMEZONE('{self.timezone}', MAX(cl.CHANGE_TIMESTAMP)) AS LATEST_CHANGE,
                LISTAGG(DISTINCT cl.USER_EMAIL, ', ') AS SUBMITTED_BY,
                ROUND(COALESCE(MAX(ak.KPI_RATIO), 0) * 100, 1) AS CURRENT_SCORE,
                MAX(cl.FILE_PATH) AS FILE_PATH,
                -- Prioritize 'Excel Upload' over other types (MAX would pick 'Manual Entry' alphabetically)
                CASE
                    WHEN MAX(CASE WHEN cl.ASSESSMENT_TYPE = 'Excel Upload' THEN 1 ELSE 0 END) = 1 THEN 'Excel Upload'
                    ELSE MAX(cl.ASSESSMENT_TYPE)
                END AS ASSESSMENT_TYPE,
                -- DEBUG COLUMNS (admin only)
                CASE WHEN MAX(ak.DIVISION_ROOT) IS NOT NULL THEN TRUE ELSE FALSE END AS DEBUG_HAS_ASSESSMENT_MATCH,
                CASE
                    WHEN NULLIF(SPLIT_PART(MAX(cl.DIVISION), ' ', 1), '') IS NOT NULL THEN 'FROM_CHANGELOG'
                    WHEN MAX(ak.DIVISION_ROOT) IS NOT NULL THEN 'FROM_ASSESSMENT'
                    WHEN MAX(cid_divisions.DIVISION_ROOT) IS NOT NULL THEN 'FROM_CID_DIMENSION'
                    WHEN MAX(gpid_divisions.DIVISION_ROOT) IS NOT NULL THEN 'FROM_GPID_DIMENSION'
                    ELSE 'NO_MATCH_UNKNOWN'
                END AS DEBUG_DIVISION_SOURCE,
                COUNT(DISTINCT ak.IDENTIFIER) AS DEBUG_ASSESSMENT_ROW_COUNT
            FROM cl_base cl
            LEFT JOIN ass_keys ak
              ON  cl.HIERARCHY_MODEL = ak.HIERARCHY_MODEL
              AND cl.HIERARCHY_LEVEL = ak.HIERARCHY_LEVEL
              AND cl.IDENTIFIER      = ak.IDENTIFIER
            LEFT JOIN cid_divisions
              ON  cl.IDENTIFIER = cid_divisions.IDENTIFIER
            LEFT JOIN gpid_divisions
              ON  cl.IDENTIFIER = gpid_divisions.IDENTIFIER
            GROUP BY cl.IDENTIFIER, cl.HIERARCHY_MODEL, cl.HIERARCHY_LEVEL
            """

            # Add division filter AFTER join (critical - pre-filter in ass_base is for performance, this ensures correctness)
            division_coalesce = """COALESCE(
                NULLIF(SPLIT_PART(MAX(cl.DIVISION), ' ', 1), ''),
                MAX(ak.DIVISION_ROOT),
                MAX(cid_divisions.DIVISION_ROOT),
                MAX(gpid_divisions.DIVISION_ROOT),
                'Unknown'
            )"""

            if division:
                query += f" HAVING {division_coalesce} = ?"
                params.append(division)
            elif not is_admin and validator_business_area and validator_business_area != 'All':
                if validator_business_area == 'PA':
                    query += f" HAVING ({division_coalesce} LIKE 'PA%' OR {division_coalesce} LIKE 'IA%')"
                else:
                    query += f" HAVING {division_coalesce} LIKE '{validator_business_area}%'"

            sort_direction = "ASC" if sort_oldest_first else "DESC"
            query += f" ORDER BY LATEST_CHANGE {sort_direction}, FILE_PATH DESC NULLS LAST"

            if limit:
                query += f" LIMIT {int(limit)}"

            # Debug output - Admin only
            effective_is_admin = st.session_state.get('effective_is_admin', False)
            if effective_is_admin:
                with st.expander("🔧 [DEBUG] Query Info for get_items_pending_validation_fast (Admin Only)", expanded=False):
                    st.write(f"**is_admin:** {is_admin}")
                    st.write(f"**user_email:** {user_email}")
                    st.write(f"**validator_business_area:** {validator_business_area}")
                    st.write(f"**division filter:** {division}")
                    st.write(f"**limit:** {limit}")
                    st.write(f"**params:** {params if params else 'None'}")
                    st.code(query, language="sql")

            # Execute query with timing
            import time
            query_start = time.time()
            result = self.session.sql(query, params).to_pandas() if params else self.session.sql(query).to_pandas()
            query_elapsed = time.time() - query_start

            # Get CTE row counts for performance analysis (admin only)
            cte_counts = {}
            if effective_is_admin:
                try:
                    # Count cl_base rows
                    cl_base_query = f"""
                    SELECT COUNT(*) as row_count
                    FROM {self.change_log_table}
                    WHERE IS_VALIDATED IS NULL
                      AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
                    """
                    cte_counts['cl_base'] = self.session.sql(cl_base_query).collect()[0]['ROW_COUNT']

                    # Count ass_base rows (with filters)
                    ass_base_query = f"""
                    SELECT COUNT(*) as row_count
                    FROM {self.assessments_rls}
                    WHERE 1=1
                      {division_filter_clause}
                      {rls_filter_clause}
                    """
                    cte_counts['ass_base'] = self.session.sql(ass_base_query, params if params else []).collect()[0]['ROW_COUNT']
                except Exception as e:
                    st.warning(f"Could not get CTE counts: {e}")

            if effective_is_admin:
                with st.expander("🔧 [DEBUG] Query Performance & Results (Admin Only)", expanded=False):
                    st.write("### ⏱️ Performance Metrics")
                    st.write(f"**Query execution time:** {query_elapsed:.2f}s")
                    st.write(f"**Rows returned:** {len(result)}")

                    if cte_counts:
                        st.write("### 📊 CTE Row Counts")
                        st.write(f"**cl_base** (pending changelog entries): {cte_counts.get('cl_base', 'N/A'):,}")
                        st.write(f"**ass_base** (assessments after division+RLS filter): {cte_counts.get('ass_base', 'N/A'):,}")
                        if cte_counts.get('cl_base', 0) > 0 and cte_counts.get('ass_base', 0) > 0:
                            st.write(f"**ass_keys unpivoted rows** (estimated): ~{cte_counts.get('ass_base', 0) * 14:,} (ass_base × 14 levels)")

                    st.write("### 🔍 Result Preview")
                    if not result.empty:
                        # Show debug columns if present
                        debug_cols = [col for col in result.columns if col.startswith('DEBUG_')]
                        if debug_cols:
                            st.write("**Debug Column Summary:**")
                            unknown_divisions = result[result['DIVISION'] == 'Unknown']
                            if not unknown_divisions.empty:
                                st.warning(f"⚠️ {len(unknown_divisions)} item(s) show 'Unknown' division")
                                st.write(f"  - Items without assessment match: {unknown_divisions['DEBUG_HAS_ASSESSMENT_MATCH'].value_counts().get(False, 0)}")
                                st.write("**First 5 'Unknown' items:**")
                                st.dataframe(unknown_divisions[['IDENTIFIER', 'HIERARCHY_MODEL', 'HIERARCHY_LEVEL', 'DIVISION', 'DEBUG_DIVISION_SOURCE', 'DEBUG_HAS_ASSESSMENT_MATCH']].head())
                            else:
                                st.success("✅ All items have valid divisions")

                        st.dataframe(result.head(10))
                    else:
                        st.warning("Query returned 0 rows")

                # ENHANCED DEBUG: Show division resolution details for manual entries
                # PERFORMANCE: Collapsed by default - only runs expensive queries when manually expanded
                with st.expander("🔧 [ADMIN ONLY] Division Resolution Debug", expanded=False):
                    st.write("### Why does validation show 'Division: Unknown'?")

                    # Show manual entries in changelog
                    manual_check_query = """
                    SELECT
                        cl.IDENTIFIER,
                        cl.HIERARCHY_MODEL,
                        cl.HIERARCHY_LEVEL,
                        cl.ASSESSMENT_TYPE,
                        COUNT(*) as PENDING_CHANGES,
                        MAX(cl.CHANGE_TIMESTAMP) as LATEST_CHANGE
                    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_CHANGE_LOG cl
                    WHERE cl.ASSESSMENT_TYPE = 'Manual Entry'
                      AND (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE)
                      AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
                    GROUP BY cl.IDENTIFIER, cl.HIERARCHY_MODEL, cl.HIERARCHY_LEVEL, cl.ASSESSMENT_TYPE
                    ORDER BY LATEST_CHANGE DESC
                    LIMIT 10
                    """

                    try:
                        manual_entries = self.session.sql(manual_check_query).to_pandas()
                        if not manual_entries.empty:
                            st.write("**Manual entries in changelog:**")
                            st.dataframe(manual_entries, use_container_width=True)

                            # For each manual entry, check base table and RLS view
                            for _, row in manual_entries.head(3).iterrows():
                                ident = row['IDENTIFIER']
                                h_model = row['HIERARCHY_MODEL']
                                h_level = row['HIERARCHY_LEVEL']

                                st.write(f"**Checking: {ident} ({h_level})**")

                                # Map hierarchy level to column
                                if h_model == 'Product Line (GPID)':
                                    level_map = {
                                        'GP ID': '"GP ID"',
                                        'Product Line 1': '"Product Line 1 Code"',
                                        'Product Line 2': '"Product Line 2 Code"',
                                        'Product Line 3': '"Product Line 3 Code"',
                                        'Product Group': '"Product Group"'
                                    }
                                    id_col = level_map.get(h_level, '"GP ID"')
                                else:
                                    id_col = '"CID"'

                                # Check base table
                                base_query = f"""
                                SELECT
                                    {id_col} as IDENTIFIER,
                                    HIERARCHY_MODEL,
                                    TEMP_DIVISION,
                                    "Division",
                                    IDENTIFIER_SOURCE,
                                    FLAG_REVIEW_NEEDED,
                                    ASSESSMENT_STATUS
                                FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                                WHERE {id_col} = ?
                                """

                                try:
                                    base_result = self.session.sql(base_query, [ident]).to_pandas()
                                    if not base_result.empty:
                                        st.success(f"✅ Found in T_CIRCULARITY_ASSESSMENTS (base table)")
                                        st.dataframe(base_result, use_container_width=True)

                                        # Check critical fields
                                        b_row = base_result.iloc[0]
                                        st.write("**Base Table Checks:**")
                                        st.write(f"- TEMP_DIVISION: {b_row.get('TEMP_DIVISION', 'N/A')}")
                                        # Try both Division and DIVISION (pandas case handling)
                                        division_val = b_row.get('Division', b_row.get('DIVISION', 'N/A'))
                                        st.write(f"- Division: {division_val}")
                                        st.write(f"- IDENTIFIER_SOURCE: {b_row.get('IDENTIFIER_SOURCE', 'N/A')}")

                                        temp_div = b_row.get('TEMP_DIVISION')
                                        div_val = b_row.get('Division', b_row.get('DIVISION'))
                                        if temp_div is None and div_val is None:
                                            st.error("❌ Both TEMP_DIVISION and Division are NULL - this causes 'Unknown'")
                                    else:
                                        st.error(f"❌ NOT found in T_CIRCULARITY_ASSESSMENTS")
                                        st.warning("Skeleton record missing - this will cause 'Unknown'")

                                except Exception as e:
                                    st.error(f"Error checking base table: {str(e)}")

                                # Check RLS view
                                rls_query = f"""
                                SELECT
                                    {id_col} as IDENTIFIER,
                                    TEMP_DIVISION,
                                    "Division",
                                    IDENTIFIER_SOURCE
                                FROM PERSISTENT_CIRCULARITY.V_CIRCULARITY_ASSESSMENTS_WITH_RLS
                                WHERE {id_col} = ?
                                """

                                try:
                                    rls_result = self.session.sql(rls_query, [ident]).to_pandas()
                                    if not rls_result.empty:
                                        st.success(f"✅ Visible in V_CIRCULARITY_ASSESSMENTS_WITH_RLS (RLS view)")
                                        st.dataframe(rls_result, use_container_width=True)
                                        st.info("JOIN in validation query will find this record")
                                    else:
                                        st.error(f"❌ NOT visible in V_CIRCULARITY_ASSESSMENTS_WITH_RLS")
                                        st.warning("""
                                        **LEFT JOIN will return NULL → Division shows as 'Unknown'**

                                        Possible causes:
                                        1. Division column is NULL (RLS can't filter NULL values)
                                        2. User doesn't have RLS access to this division
                                        3. RLS function blocks record
                                        """)

                                except Exception as e:
                                    st.error(f"Error checking RLS view: {str(e)}")

                                st.write("---")
                        else:
                            st.info("No manual entries found in changelog")

                    except Exception as e:
                        st.error(f"Error checking manual entries: {str(e)}")

                    # Explain the COALESCE logic
                    st.write("### Division Resolution Logic:")
                    st.code("""
                    COALESCE(
                        SPLIT_PART(ass.TEMP_DIVISION, ' ', 1),  -- Try TEMP_DIVISION first
                        SPLIT_PART(ass."Division", ' ', 1),     -- Then try Division
                        'Unknown'                                -- Default if both NULL
                    ) as DIVISION

                    This returns 'Unknown' when:
                    - LEFT JOIN to RLS view returns NULL (no match found)
                    - Both TEMP_DIVISION and "Division" are NULL in joined record
                    - Record filtered out by RLS (user doesn't have access)
                    """, language="sql")

            return result

        except Exception as e:
            st.error(f"Error getting pending items (fast): {str(e)}")
            import traceback
            st.error(traceback.format_exc())
            return pd.DataFrame()

    def calculate_proposed_scores(self, identifiers: List[str], hierarchy_models: List[str]) -> pd.DataFrame:
        """
        Calculate proposed scores ONLY for selected items (on-demand)
        Much faster than calculating for all items

        Args:
            identifiers: List of identifier values to calculate scores for
            hierarchy_models: List of hierarchy models corresponding to identifiers

        Returns:
            DataFrame with columns: IDENTIFIER, HIERARCHY_MODEL, PROPOSED_SCORE
        """
        try:
            if not identifiers:
                return pd.DataFrame()

            # Build WHERE clause for selected items
            item_conditions = []
            for ident, model in zip(identifiers, hierarchy_models):
                item_conditions.append(f"(cl.IDENTIFIER = '{ident}' AND cl.HIERARCHY_MODEL = '{model}')")

            items_filter = " OR ".join(item_conditions)

            # Calculate proposed scores ONLY for selected items
            # Use a different approach: get ALL items with pending changes, then calculate scores
            # This handles items with only non-KPI changes (they should show current score, not 0%)
            query = f"""
            WITH items_with_changes AS (
                -- Get all unique identifiers with pending changes
                SELECT DISTINCT
                    cl.IDENTIFIER,
                    cl.HIERARCHY_MODEL,
                    cl.HIERARCHY_LEVEL
                FROM {self.change_log_table} cl
                WHERE ({items_filter})
                AND cl.IS_VALIDATED IS NULL
                AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
            ),
            pending_kpi_changes AS (
                -- Get only KPI changes for score calculation
                SELECT
                    cl.IDENTIFIER,
                    cl.HIERARCHY_MODEL,
                    cl.FIELD_UPDATED,
                    cl.NEW_VALUE
                FROM {self.change_log_table} cl
                WHERE ({items_filter})
                AND cl.IS_VALIDATED IS NULL
                AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
                AND cl.FIELD_UPDATED IN ('KPI1_Design', 'KPI2_Sourcing', 'KPI3_Wastetolandfill',
                                         'KPI4_PackagingandLogistics', 'KPI5_Efficiency',
                                         'KPI6_Lifetime', 'KPI7_Takeback', 'KPI8_Recycling')
            )
            SELECT
                ic.IDENTIFIER,
                ic.HIERARCHY_MODEL,
                ROUND((
                    CASE WHEN COALESCE(
                        MAX(CASE WHEN pc.FIELD_UPDATED = 'KPI1_Design' THEN TRY_CAST(pc.NEW_VALUE::STRING AS NUMBER) END),
                        MAX(ass."KPI1_Design"), 0) > 0 THEN 1 ELSE 0 END +
                    CASE WHEN COALESCE(
                        MAX(CASE WHEN pc.FIELD_UPDATED = 'KPI2_Sourcing' THEN TRY_CAST(pc.NEW_VALUE::STRING AS NUMBER) END),
                        MAX(ass."KPI2_Sourcing"), 0) > 0 THEN 1 ELSE 0 END +
                    CASE WHEN COALESCE(
                        MAX(CASE WHEN pc.FIELD_UPDATED = 'KPI3_Wastetolandfill' THEN TRY_CAST(pc.NEW_VALUE::STRING AS NUMBER) END),
                        MAX(ass."KPI3_Wastetolandfill"), 0) > 0 THEN 1 ELSE 0 END +
                    CASE WHEN COALESCE(
                        MAX(CASE WHEN pc.FIELD_UPDATED = 'KPI4_PackagingandLogistics' THEN TRY_CAST(pc.NEW_VALUE::STRING AS NUMBER) END),
                        MAX(ass."KPI4_PackagingandLogistics"), 0) > 0 THEN 1 ELSE 0 END +
                    CASE WHEN COALESCE(
                        MAX(CASE WHEN pc.FIELD_UPDATED = 'KPI5_Efficiency' THEN TRY_CAST(pc.NEW_VALUE::STRING AS NUMBER) END),
                        MAX(ass."KPI5_Efficiency"), 0) > 0 THEN 1 ELSE 0 END +
                    CASE WHEN COALESCE(
                        MAX(CASE WHEN pc.FIELD_UPDATED = 'KPI6_Lifetime' THEN TRY_CAST(pc.NEW_VALUE::STRING AS NUMBER) END),
                        MAX(ass."KPI6_Lifetime"), 0) > 0 THEN 1 ELSE 0 END +
                    CASE WHEN COALESCE(
                        MAX(CASE WHEN pc.FIELD_UPDATED = 'KPI7_Takeback' THEN TRY_CAST(pc.NEW_VALUE::STRING AS NUMBER) END),
                        MAX(ass."KPI7_Takeback"), 0) > 0 THEN 1 ELSE 0 END +
                    CASE WHEN COALESCE(
                        MAX(CASE WHEN pc.FIELD_UPDATED = 'KPI8_Recycling' THEN TRY_CAST(pc.NEW_VALUE::STRING AS NUMBER) END),
                        MAX(ass."KPI8_Recycling"), 0) > 0 THEN 1 ELSE 0 END
                ) / 8.0 * 100, 1) as PROPOSED_SCORE
            FROM items_with_changes ic
            LEFT JOIN pending_kpi_changes pc
                ON ic.IDENTIFIER = pc.IDENTIFIER AND ic.HIERARCHY_MODEL = pc.HIERARCHY_MODEL
            LEFT JOIN {self.assessments_rls} ass
                ON ((ic.HIERARCHY_MODEL = 'Product Line (GPID)' AND ic.HIERARCHY_LEVEL = 'GP ID' AND ic.IDENTIFIER = ass."GP ID")
                OR (ic.HIERARCHY_MODEL = 'Product Line (GPID)' AND ic.HIERARCHY_LEVEL = 'Product Group' AND ic.IDENTIFIER = ass."Product Group")
                OR (ic.HIERARCHY_MODEL = 'Product Line (GPID)' AND ic.HIERARCHY_LEVEL = 'Product Line 1' AND ic.IDENTIFIER = ass."Product Line 1 Code")
                OR (ic.HIERARCHY_MODEL = 'Product Line (GPID)' AND ic.HIERARCHY_LEVEL = 'Product Line 2' AND ic.IDENTIFIER = ass."Product Line 2 Code")
                OR (ic.HIERARCHY_MODEL = 'Product Line (GPID)' AND ic.HIERARCHY_LEVEL = 'Product Line 3' AND ic.IDENTIFIER = ass."Product Line 3 Code")
                OR (ic.HIERARCHY_MODEL = 'Offering Tree (CID)' AND ic.IDENTIFIER = ass."CID"))
            GROUP BY ic.IDENTIFIER, ic.HIERARCHY_MODEL
            """

            result = self.session.sql(query).to_pandas()
            return result

        except Exception as e:
            st.error(f"Error calculating proposed scores: {str(e)}")
            logger.error("Proposed score calculation failed", exception=e, identifiers=identifiers)
            return pd.DataFrame()

    def get_excel_files_pending_validation(self, division: str = None, user_email: str = None, limit: int = None) -> pd.DataFrame:
        """
        Get Excel files with pending validation, grouped by FILE_PATH.
        Returns file metadata including a sample identifier for score calculation.
        Score is calculated separately using calculate_proposed_scores() with the sample identifier.

        Args:
            division: Optional division filter
            user_email: Optional user email for scope filtering
            limit: Optional limit on number of files to return

        Returns:
            DataFrame with columns: FILE_PATH, ITEM_COUNT, DIVISIONS, HIERARCHY_LEVELS,
                                   SAMPLE_IDENTIFIER, HIERARCHY_MODEL, SUBMITTED_BY, LATEST_CHANGE, IDENTIFIERS
        """
        try:
            from config import is_current_user_admin

            is_admin = is_current_user_admin()
            validator_business_area = None

            # Get validator scope if not admin
            if not is_admin and user_email:
                scope = self.get_user_permissions(user_email)
                validator_business_area = scope.get('business_area')

            # Simple query - just get file metadata, no score calculation
            # Score will be calculated using calculate_proposed_scores() with SAMPLE_IDENTIFIER
            query = f"""
            SELECT
                cl.FILE_PATH,
                COUNT(DISTINCT cl.IDENTIFIER) AS ITEM_COUNT,
                LISTAGG(DISTINCT COALESCE(SPLIT_PART(cl.DIVISION, ' ', 1), 'Unknown'), ', ') WITHIN GROUP (ORDER BY COALESCE(SPLIT_PART(cl.DIVISION, ' ', 1), 'Unknown')) AS DIVISIONS,
                LISTAGG(DISTINCT cl.HIERARCHY_LEVEL, ', ') WITHIN GROUP (ORDER BY COALESCE(cl.HIERARCHY_LEVEL, '')) AS HIERARCHY_LEVELS,
                MIN(cl.IDENTIFIER) AS SAMPLE_IDENTIFIER,
                MAX(cl.HIERARCHY_MODEL) AS HIERARCHY_MODEL,
                LISTAGG(DISTINCT cl.USER_EMAIL, ', ') WITHIN GROUP (ORDER BY COALESCE(cl.USER_EMAIL, '')) AS SUBMITTED_BY,
                CONVERT_TIMEZONE('{self.timezone}', MAX(cl.CHANGE_TIMESTAMP)) AS LATEST_CHANGE,
                LISTAGG(DISTINCT cl.IDENTIFIER, ',') WITHIN GROUP (ORDER BY cl.IDENTIFIER) AS IDENTIFIERS
            FROM {self.change_log_table} cl
            WHERE cl.FILE_PATH IS NOT NULL
              AND cl.FILE_PATH != ''
              AND cl.ASSESSMENT_TYPE = 'Excel Upload'
              AND cl.IS_VALIDATED IS NULL
              AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
            GROUP BY cl.FILE_PATH
            """

            # Add division/business area filter
            having_clause = ""

            if division and division != "All":
                having_clause = f" HAVING LISTAGG(DISTINCT COALESCE(SPLIT_PART(cl.DIVISION, ' ', 1), 'Unknown'), ', ') LIKE '%{division}%'"
            elif not is_admin and validator_business_area and validator_business_area != 'All':
                if validator_business_area == 'PA':
                    having_clause = " HAVING (LISTAGG(DISTINCT COALESCE(SPLIT_PART(cl.DIVISION, ' ', 1), 'Unknown'), ', ') LIKE '%PA%' OR LISTAGG(DISTINCT COALESCE(SPLIT_PART(cl.DIVISION, ' ', 1), 'Unknown'), ', ') LIKE '%IA%')"
                else:
                    having_clause = f" HAVING LISTAGG(DISTINCT COALESCE(SPLIT_PART(cl.DIVISION, ' ', 1), 'Unknown'), ', ') LIKE '%{validator_business_area}%'"

            query += having_clause
            query += " ORDER BY LATEST_CHANGE DESC"

            if limit:
                query += f" LIMIT {int(limit)}"

            result = self.session.sql(query).to_pandas()
            return result

        except Exception as e:
            st.error(f"Error getting Excel files pending validation: {str(e)}")
            logger.error("Excel files pending validation query failed", exception=e)
            return pd.DataFrame()

    def get_items_for_file(self, file_path: str) -> pd.DataFrame:
        """
        Get all pending items for a specific Excel file.
        Returns item metadata only - score is calculated separately using calculate_proposed_scores().

        Args:
            file_path: The FILE_PATH to filter by

        Returns:
            DataFrame with item details for the specified file (no score - use calculate_proposed_scores)
        """
        try:
            # Simple query - just get item metadata, no score calculation
            # Score will be calculated using calculate_proposed_scores() in the UI
            query = f"""
            SELECT
                IDENTIFIER,
                HIERARCHY_MODEL,
                HIERARCHY_LEVEL,
                COALESCE(NULLIF(SPLIT_PART(MAX(DIVISION), ' ', 1), ''), 'Unknown') AS DIVISION,
                COUNT(*) AS CHANGE_COUNT
            FROM {self.change_log_table}
            WHERE FILE_PATH = ?
              AND IS_VALIDATED IS NULL
              AND (APPLIED_TO_MAIN = FALSE OR APPLIED_TO_MAIN IS NULL)
            GROUP BY IDENTIFIER, HIERARCHY_MODEL, HIERARCHY_LEVEL
            ORDER BY IDENTIFIER
            """

            result = self.session.sql(query, [file_path]).to_pandas()
            return result

        except Exception as e:
            st.error(f"Error getting items for file: {str(e)}")
            logger.error("Get items for file failed", exception=e, file_path=file_path)
            return pd.DataFrame()

    def get_validated_excel_files(self, status_filter: str = "all", days_back: int = 30,
                                   division: str = None, validator: str = None,
                                   file_name_search: str = None) -> pd.DataFrame:
        """
        Get validated Excel files grouped by FILE_PATH for audit purposes.

        Args:
            status_filter: "all", "approved", or "rejected"
            days_back: Number of days to look back (default 30)
            division: Optional division filter (e.g., "ELSB")
            validator: Optional validator email filter
            file_name_search: Optional file name search string

        Returns:
            DataFrame with columns: FILE_PATH, ITEM_COUNT, DIVISIONS, STATUS,
                                   VALIDATED_BY, VALIDATION_DATE, IDENTIFIERS
        """
        try:
            # Build status filter
            status_clause = ""
            if status_filter == "approved":
                status_clause = "AND cl.IS_VALIDATED = TRUE"
            elif status_filter == "rejected":
                status_clause = "AND cl.IS_VALIDATED = FALSE"
            else:
                status_clause = "AND cl.IS_VALIDATED IS NOT NULL"

            # Build additional filters
            additional_filters = ""
            if division:
                additional_filters += f"\n                  AND SPLIT_PART(cl.DIVISION, ' ', 1) = '{division}'"
            if validator:
                additional_filters += f"\n                  AND cl.VALIDATION_USER_EMAIL = '{validator}'"
            if file_name_search:
                # Escape single quotes for SQL safety
                safe_search = file_name_search.replace("'", "''")
                additional_filters += f"\n                  AND LOWER(cl.FILE_PATH) LIKE LOWER('%{safe_search}%')"

            query = f"""
            WITH validated_excel AS (
                SELECT
                    cl.FILE_PATH,
                    cl.IDENTIFIER,
                    cl.HIERARCHY_MODEL,
                    cl.HIERARCHY_LEVEL,
                    cl.IS_VALIDATED,
                    cl.VALIDATION_USER_EMAIL AS VALIDATED_BY,
                    cl.CHANGE_VALIDATION_TIMESTAMP AS VALIDATION_TIMESTAMP,
                    cl.VALIDATION_COMMENT AS REJECTION_REASON
                FROM {self.change_log_table} cl
                WHERE cl.FILE_PATH IS NOT NULL
                  AND cl.FILE_PATH != ''
                  AND cl.ASSESSMENT_TYPE = 'Excel Upload'
                  {status_clause}
                  AND cl.CHANGE_VALIDATION_TIMESTAMP >= DATEADD(day, -{days_back}, CURRENT_TIMESTAMP()){additional_filters}
            ),
            changelog_scores AS (
                SELECT
                    IDENTIFIER,
                    MAX(CASE
                        WHEN FIELD_UPDATED = 'KPI_Ratio'
                        THEN TRY_TO_DOUBLE(NEW_VALUE::STRING) * 100
                        ELSE NULL
                    END) AS PROPOSED_SCORE
                FROM {self.change_log_table}
                WHERE IS_VALIDATED IS NOT NULL
                GROUP BY IDENTIFIER
            ),
            assessment_scores AS (
                -- Uses UNION to handle all hierarchy levels (CID, GP ID, Product Line 1/2/3, etc.)
                SELECT "CID" AS IDENTIFIER, COALESCE("KPI_Ratio", 0) * 100 AS CURRENT_SCORE FROM {self.assessments_rls} WHERE "CID" IS NOT NULL
                UNION ALL
                SELECT "GP ID" AS IDENTIFIER, COALESCE("KPI_Ratio", 0) * 100 AS CURRENT_SCORE FROM {self.assessments_rls} WHERE "GP ID" IS NOT NULL
                UNION ALL
                SELECT "Product Group" AS IDENTIFIER, COALESCE("KPI_Ratio", 0) * 100 AS CURRENT_SCORE FROM {self.assessments_rls} WHERE "Product Group" IS NOT NULL
                UNION ALL
                SELECT "Product Line 1 Code" AS IDENTIFIER, COALESCE("KPI_Ratio", 0) * 100 AS CURRENT_SCORE FROM {self.assessments_rls} WHERE "Product Line 1 Code" IS NOT NULL
                UNION ALL
                SELECT "Product Line 2 Code" AS IDENTIFIER, COALESCE("KPI_Ratio", 0) * 100 AS CURRENT_SCORE FROM {self.assessments_rls} WHERE "Product Line 2 Code" IS NOT NULL
                UNION ALL
                SELECT "Product Line 3 Code" AS IDENTIFIER, COALESCE("KPI_Ratio", 0) * 100 AS CURRENT_SCORE FROM {self.assessments_rls} WHERE "Product Line 3 Code" IS NOT NULL
            ),
            file_items AS (
                SELECT DISTINCT
                    ve.FILE_PATH,
                    ve.IDENTIFIER,
                    ve.HIERARCHY_MODEL,
                    ve.HIERARCHY_LEVEL,
                    ve.IS_VALIDATED,
                    ve.VALIDATED_BY,
                    ve.VALIDATION_TIMESTAMP,
                    ve.REJECTION_REASON,
                    COALESCE(
                        SPLIT_PART(COALESCE(ass.TEMP_DIVISION, ass."Division"), ' ', 1),
                        'Unknown'
                    ) AS DIVISION,
                    COALESCE(cs.PROPOSED_SCORE, ascore.CURRENT_SCORE) AS SCORE
                FROM validated_excel ve
                LEFT JOIN {self.assessments_rls} ass
                    ON ((ve.HIERARCHY_MODEL = 'Product Line (GPID)' AND ve.HIERARCHY_LEVEL = 'GP ID' AND ve.IDENTIFIER = ass."GP ID")
                    OR (ve.HIERARCHY_MODEL = 'Product Line (GPID)' AND ve.HIERARCHY_LEVEL = 'Product Group' AND ve.IDENTIFIER = ass."Product Group")
                    OR (ve.HIERARCHY_MODEL = 'Product Line (GPID)' AND ve.HIERARCHY_LEVEL = 'Product Line 1' AND ve.IDENTIFIER = ass."Product Line 1 Code")
                    OR (ve.HIERARCHY_MODEL = 'Product Line (GPID)' AND ve.HIERARCHY_LEVEL = 'Product Line 2' AND ve.IDENTIFIER = ass."Product Line 2 Code")
                    OR (ve.HIERARCHY_MODEL = 'Product Line (GPID)' AND ve.HIERARCHY_LEVEL = 'Product Line 3' AND ve.IDENTIFIER = ass."Product Line 3 Code")
                    OR (ve.HIERARCHY_MODEL = 'Offering Tree (CID)' AND ve.IDENTIFIER = ass."CID"))
                LEFT JOIN changelog_scores cs ON ve.IDENTIFIER = cs.IDENTIFIER
                LEFT JOIN assessment_scores ascore ON ve.IDENTIFIER = ascore.IDENTIFIER
            )
            SELECT
                fi.FILE_PATH,
                COUNT(DISTINCT fi.IDENTIFIER) AS ITEM_COUNT,
                LISTAGG(DISTINCT fi.DIVISION, ', ') WITHIN GROUP (ORDER BY fi.DIVISION) AS DIVISIONS,
                LISTAGG(DISTINCT fi.HIERARCHY_LEVEL, ', ') WITHIN GROUP (ORDER BY fi.HIERARCHY_LEVEL) AS HIERARCHY_LEVELS,
                -- Status: if all approved = Approved, if all rejected = Rejected, else Mixed
                CASE
                    WHEN COUNT(DISTINCT fi.IS_VALIDATED) = 1 AND MAX(CASE WHEN fi.IS_VALIDATED THEN 1 ELSE 0 END) = 1 THEN 'Approved'
                    WHEN COUNT(DISTINCT fi.IS_VALIDATED) = 1 AND MAX(CASE WHEN fi.IS_VALIDATED THEN 1 ELSE 0 END) = 0 THEN 'Rejected'
                    ELSE 'Mixed'
                END AS STATUS,
                LISTAGG(DISTINCT fi.VALIDATED_BY, ', ') WITHIN GROUP (ORDER BY fi.VALIDATED_BY) AS VALIDATED_BY,
                CONVERT_TIMEZONE('{self.timezone}', MAX(fi.VALIDATION_TIMESTAMP)) AS VALIDATION_DATE,
                LISTAGG(DISTINCT fi.IDENTIFIER, ',') WITHIN GROUP (ORDER BY fi.IDENTIFIER) AS IDENTIFIERS,
                MAX(fi.HIERARCHY_MODEL) AS HIERARCHY_MODEL,
                MAX(fi.REJECTION_REASON) AS REJECTION_REASON,
                ROUND(AVG(fi.SCORE), 1) AS AVG_SCORE
            FROM file_items fi
            GROUP BY fi.FILE_PATH
            ORDER BY VALIDATION_DATE DESC
            """

            result = self.session.sql(query).to_pandas()
            return result

        except Exception as e:
            st.error(f"Error getting validated Excel files: {str(e)}")
            logger.error("Validated Excel files query failed", exception=e)
            return pd.DataFrame()

    def get_validated_items_for_file(self, file_path: str) -> pd.DataFrame:
        """
        Get all validated items for a specific Excel file.

        Args:
            file_path: The FILE_PATH to filter by

        Returns:
            DataFrame with validated item details for the specified file
        """
        try:
            query = f"""
            SELECT DISTINCT
                cl.IDENTIFIER,
                cl.HIERARCHY_MODEL,
                cl.HIERARCHY_LEVEL,
                cl.IS_VALIDATED,
                cl.VALIDATED_BY,
                CONVERT_TIMEZONE('{self.timezone}', cl.VALIDATION_TIMESTAMP) AS VALIDATION_DATE,
                cl.REJECTION_REASON,
                COALESCE(
                    SPLIT_PART(COALESCE(ass.TEMP_DIVISION, ass."Division"), ' ', 1),
                    'Unknown'
                ) AS DIVISION,
                ROUND(COALESCE(MAX(ass."KPI_RATIO") OVER (PARTITION BY cl.IDENTIFIER), 0) * 100, 1) AS CURRENT_SCORE
            FROM {self.change_log_table} cl
            LEFT JOIN {self.assessments_rls} ass
                ON ((cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'GP ID' AND cl.IDENTIFIER = ass."GP ID")
                OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Group' AND cl.IDENTIFIER = ass."Product Group")
                OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Line 1' AND cl.IDENTIFIER = ass."Product Line 1 Code")
                OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Line 2' AND cl.IDENTIFIER = ass."Product Line 2 Code")
                OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Line 3' AND cl.IDENTIFIER = ass."Product Line 3 Code")
                OR (cl.HIERARCHY_MODEL = 'Offering Tree (CID)' AND cl.IDENTIFIER = ass."CID"))
            WHERE cl.FILE_PATH = ?
              AND cl.IS_VALIDATED IS NOT NULL
            ORDER BY cl.IDENTIFIER
            """

            result = self.session.sql(query, [file_path]).to_pandas()
            return result

        except Exception as e:
            st.error(f"Error getting validated items for file: {str(e)}")
            logger.error("Get validated items for file failed", exception=e, file_path=file_path)
            return pd.DataFrame()

    def get_pending_changes_for_item(self, identifier: str, hierarchy_model: str) -> pd.DataFrame:
        """Get all pending changes for a specific item"""
        try:
            # Debug: First check what's in the table for this identifier (admin only)
            from config import is_current_user_admin
            import streamlit as st
            is_admin = is_current_user_admin()

            # Only show detailed debug once per session to avoid clutter
            show_detailed_debug = is_admin and not st.session_state.get('debug_shown_for_save', False)

            if show_detailed_debug:
                debug_query = f"""
                SELECT
                    CHANGE_ID,
                    FIELD_UPDATED,
                    OLD_VALUE,
                    NEW_VALUE,
                    IS_VALIDATED,
                    APPLIED_TO_MAIN,
                    ASSESSMENT_TYPE,
                    CHANGE_TIMESTAMP
                FROM {self.change_log_table}
                WHERE IDENTIFIER = ?
                ORDER BY CHANGE_TIMESTAMP DESC
                LIMIT 50
                """
                debug_result = self.session.sql(debug_query, [identifier]).to_pandas()

                if not debug_result.empty:
                    # Count pending vs validated
                    pending_count = len(debug_result[(debug_result['IS_VALIDATED'].isna()) | (debug_result['IS_VALIDATED'] == False)])
                    validated_count = len(debug_result[debug_result['IS_VALIDATED'] == True])

                    st.warning(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: Found {len(debug_result)} total records for {identifier} ({pending_count} pending, {validated_count} validated)")

                    with st.expander("🔧 [ADMIN ONLY] View all change log records", expanded=False):
                        st.dataframe(debug_result, use_container_width=True, hide_index=True)
                else:
                    st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: No records found in change log for {identifier}")

                # Mark as shown
                st.session_state.debug_shown_for_save = True

            query = f"""
            SELECT
                cl.CHANGE_ID,
                CONVERT_TIMEZONE('{self.timezone}', cl.CHANGE_TIMESTAMP) as CHANGE_TIMESTAMP,
                cl.USER_EMAIL,
                cl.HIERARCHY_MODEL,
                cl.HIERARCHY_LEVEL,
                cl.IDENTIFIER,
                cl.FIELD_UPDATED,
                cl.OLD_VALUE,
                cl.NEW_VALUE,
                cl.USER_COMMENT,
                cl.ASSESSMENT_TYPE,
                cl.FILE_PATH,
                cl.IS_VALIDATED,
                cl.APPLIED_TO_MAIN,
                COALESCE(SPLIT_PART(COALESCE(ass.TEMP_DIVISION, ass."Division"), ' ', 1), 'Unknown') as DIVISION
            FROM {self.change_log_table} cl
            LEFT JOIN {self.assessments_rls} ass
                ON ((cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'GP ID' AND cl.IDENTIFIER = ass."GP ID")
                OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Group' AND cl.IDENTIFIER = ass."Product Group")
                OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Line 1' AND cl.IDENTIFIER = ass."Product Line 1 Code")
                OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Line 2' AND cl.IDENTIFIER = ass."Product Line 2 Code")
                OR (cl.HIERARCHY_MODEL = 'Product Line (GPID)' AND cl.HIERARCHY_LEVEL = 'Product Line 3' AND cl.IDENTIFIER = ass."Product Line 3 Code")
                OR (cl.HIERARCHY_MODEL = 'Offering Tree (CID)' AND cl.IDENTIFIER = ass."CID"))
            WHERE (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE)
            AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)
            AND cl.IDENTIFIER = ?
            AND cl.HIERARCHY_MODEL = ?
            ORDER BY cl.CHANGE_TIMESTAMP DESC
            """

            result = self.session.sql(query, [identifier, hierarchy_model]).to_pandas()

            # Debug: Show what the filtered query returned (admin only, once per save)
            if show_detailed_debug:
                if not result.empty:
                    # Count by assessment type
                    type_counts = result['ASSESSMENT_TYPE'].value_counts().to_dict()
                    type_summary = ", ".join([f"{count} {atype}" for atype, count in type_counts.items()])

                    st.warning(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: After filtering, found {len(result)} pending changes ({type_summary})")

                    with st.expander("🔧 [ADMIN ONLY] View pending changes details", expanded=False):
                        display_cols = ['CHANGE_ID', 'FIELD_UPDATED', 'OLD_VALUE', 'NEW_VALUE', 'ASSESSMENT_TYPE', 'CHANGE_TIMESTAMP']
                        st.dataframe(result[display_cols], use_container_width=True, hide_index=True)
                else:
                    st.info(f"🔧 **[ADMIN ONLY]** 🔍 DEBUG: No pending changes found after filtering")

            # Convert JSON strings back to readable format
            if not result.empty:
                for col in ['OLD_VALUE', 'NEW_VALUE']:
                    if col in result.columns:
                        result[col] = result[col].apply(self._format_json_value)

            return result

        except Exception as e:
            st.error(f"Error getting changes for item {identifier}: {str(e)}")
            return pd.DataFrame()

    def get_pending_changes(self, filter_division: str = None,
                           filter_user: str = None,
                           user_email: str = None) -> pd.DataFrame:
        """Get all pending changes awaiting validation"""
        try:
            admins = self._get_admin_list()
            is_admin = user_email and user_email.lower() in admins

            query = f"""
            SELECT
                cl.CHANGE_ID,
                CONVERT_TIMEZONE('{self.timezone}', cl.CHANGE_TIMESTAMP) as CHANGE_TIMESTAMP,
                cl.USER_EMAIL,
                cl.HIERARCHY_MODEL,
                cl.HIERARCHY_LEVEL,
                cl.IDENTIFIER,
                cl.FIELD_UPDATED,
                cl.OLD_VALUE,
                cl.NEW_VALUE,
                cl.USER_COMMENT,
                cl.ASSESSMENT_TYPE,
                cl.FILE_PATH,
                COALESCE(NULLIF(cl.DIVISION, ''), 'Unknown') as DIVISION
            FROM {self.change_log_table} cl
            WHERE (cl.IS_VALIDATED IS NULL OR cl.IS_VALIDATED = FALSE)
            AND (cl.APPLIED_TO_MAIN = FALSE OR cl.APPLIED_TO_MAIN IS NULL)"""

            # Add division access filtering for non-admin users
            if not is_admin:
                query += """
            AND cl.DIVISION IS NOT NULL
            AND cl.DIVISION != ''
            AND cl.DIVISION IN (
                SELECT DIVISION
                FROM TABLE(RLS.ESG_APPLY_RLS('ESG_CIRCULARITY', 0, 2))
            )"""

            params = []

            if filter_division:
                query += " AND DIVISION = ?"
                params.append(filter_division)

            if filter_user:
                query += " AND cl.USER_EMAIL = ?"
                params.append(filter_user)

            query += " ORDER BY cl.CHANGE_TIMESTAMP DESC"

            result = self.session.sql(query, params).to_pandas() if params else self.session.sql(query).to_pandas()

            # Convert JSON strings back to readable format
            if not result.empty:
                for col in ['OLD_VALUE', 'NEW_VALUE']:
                    if col in result.columns:
                        result[col] = result[col].apply(self._format_json_value)

            return result

        except Exception as e:
            st.error(f"Error fetching pending changes: {str(e)}")
            return pd.DataFrame()

    def get_validated_assessments_summary(self, show_approved: bool = True,
                                          show_rejected: bool = True,
                                          days_back: int = 30,
                                          user_email: str = None,
                                          filter_division: str = None,
                                          limit: int = 50,
                                          offset: int = 0,
                                          sort_oldest_first: bool = False) -> tuple[pd.DataFrame, int]:
        """
        Get assessment-level summary of validated changes with RLS filtering

        Args:
            filter_division: Optional division filter (e.g., "ELSP", "IABA")
            sort_oldest_first: If True, sort by oldest first (ASC), else newest first (DESC)

        Returns:
            Tuple of (dataframe, total_count) for pagination
        """
        try:
            admins = self._get_admin_list()
            is_admin = user_email and user_email.lower() in admins

            conditions = []
            if show_approved:
                conditions.append("IS_VALIDATED = TRUE")
            if show_rejected:
                conditions.append("IS_VALIDATED = FALSE")

            if not conditions:
                return pd.DataFrame(), 0

            # OPTIMIZED: CTE-based approach with pre-filtering (same pattern as pending validation)
            # Performance: RLS and division filters applied ONCE before unpivoting (not 6 times)

            # Build division filter for ass_base CTE (applied once, before unpivot)
            division_filter_clause = ""
            if filter_division:
                division_filter_clause = f"AND SPLIT_PART(COALESCE(TEMP_DIVISION, \"Division\"), ' ', 1) = '{filter_division}'"

            # Build RLS filter for non-admin users (applied once, before unpivot)
            rls_filter_clause = ""
            if not is_admin:
                rls_filter_clause = """
                AND (TEMP_DIVISION IS NOT NULL OR "Division" IS NOT NULL)
                AND (SPLIT_PART(TEMP_DIVISION, ' ', 1) IN (
                    SELECT DIVISION FROM TABLE(RLS.ESG_APPLY_RLS('ESG_CIRCULARITY', 0, 2))
                ) OR SPLIT_PART("Division", ' ', 1) IN (
                    SELECT DIVISION FROM TABLE(RLS.ESG_APPLY_RLS('ESG_CIRCULARITY', 0, 2))
                ))"""

            query = f"""
            WITH cl_base AS (
              -- Changelog items that have been validated (approved or rejected)
              SELECT
                  HIERARCHY_MODEL,
                  HIERARCHY_LEVEL,
                  IDENTIFIER,
                  IS_VALIDATED,
                  CHANGE_VALIDATION_TIMESTAMP,
                  VALIDATION_USER_EMAIL,
                  USER_EMAIL,
                  ASSESSMENT_TYPE,
                  FILE_PATH
              FROM {self.change_log_table}
              WHERE ({' OR '.join(conditions)})
                AND IS_VALIDATED IS NOT NULL
                AND CHANGE_VALIDATION_TIMESTAMP >= DATEADD(day, -{days_back}, CURRENT_DATE())
            ),
            cid_divisions AS (
              -- Lookup divisions for CID identifiers from dimension table
              -- CID identifier can match ANY level column in the dimension
              -- Filter out NULL departments (some dimension records have NULL CID_DEPARTMENT)
              SELECT DISTINCT
                  cl.IDENTIFIER,
                  LEFT(TRIM(cd.CID_DEPARTMENT), 4) AS DIVISION_ROOT
              FROM cl_base cl
              INNER JOIN PERSISTENT_CIRCULARITY.V_CID_DIMENSION cd
                  ON cl.HIERARCHY_MODEL = 'Offering Tree (CID)'
                  AND (cd.CID = cl.IDENTIFIER
                    OR cd.CID_LEVEL_1 = cl.IDENTIFIER
                    OR cd.CID_LEVEL_2 = cl.IDENTIFIER
                    OR cd.CID_LEVEL_3 = cl.IDENTIFIER
                    OR cd.CID_LEVEL_4 = cl.IDENTIFIER
                    OR cd.CID_LEVEL_5 = cl.IDENTIFIER
                    OR cd.CID_LEVEL_6 = cl.IDENTIFIER
                    OR cd.CID_LEVEL_7 = cl.IDENTIFIER
                    OR cd.CID_LEVEL_8 = cl.IDENTIFIER)
              WHERE cd.CID_DEPARTMENT IS NOT NULL
            ),
            gpid_divisions AS (
              -- Lookup divisions for GPID identifiers from dimension table
              SELECT DISTINCT
                  cl.IDENTIFIER,
                  LEFT(TRIM(gd.DIVISION), 4) AS DIVISION_ROOT
              FROM cl_base cl
              INNER JOIN PERSISTENT_CIRCULARITY.V_GPID_DIMENSION gd
                  ON cl.HIERARCHY_MODEL = 'Product Line (GPID)'
                  AND (gd.GP_ID = cl.IDENTIFIER
                    OR gd.PRODUCT_GROUP = cl.IDENTIFIER
                    OR gd.PL1_CODE = cl.IDENTIFIER
                    OR gd.PL2_CODE = cl.IDENTIFIER
                    OR gd.PL3_CODE = cl.IDENTIFIER)
            ),
            ass_base AS (
              -- Pre-filter assessments by division + RLS ONCE (HUGE performance win)
              SELECT
                  "GP ID",
                  "Product Group",
                  "Product Line 1 Code",
                  "Product Line 2 Code",
                  "Product Line 3 Code",
                  "CID",
                  SPLIT_PART(COALESCE(TEMP_DIVISION, "Division"), ' ', 1) AS DIVISION_ROOT
              FROM {self.assessments_rls}
              WHERE 1=1
                {division_filter_clause}
                {rls_filter_clause}
            ),
            ass_keys AS (
              -- Unpivot to normalized structure for efficient equi-join
              -- GPID hierarchy (5 levels)
              SELECT 'Product Line (GPID)' AS HIERARCHY_MODEL, 'GP ID' AS HIERARCHY_LEVEL,
                     "GP ID" AS IDENTIFIER, DIVISION_ROOT
              FROM ass_base WHERE "GP ID" IS NOT NULL
              UNION ALL
              SELECT 'Product Line (GPID)', 'Product Group',
                     "Product Group", DIVISION_ROOT
              FROM ass_base WHERE "Product Group" IS NOT NULL
              UNION ALL
              SELECT 'Product Line (GPID)', 'Product Line 1',
                     "Product Line 1 Code", DIVISION_ROOT
              FROM ass_base WHERE "Product Line 1 Code" IS NOT NULL
              UNION ALL
              SELECT 'Product Line (GPID)', 'Product Line 2',
                     "Product Line 2 Code", DIVISION_ROOT
              FROM ass_base WHERE "Product Line 2 Code" IS NOT NULL
              UNION ALL
              SELECT 'Product Line (GPID)', 'Product Line 3',
                     "Product Line 3 Code", DIVISION_ROOT
              FROM ass_base WHERE "Product Line 3 Code" IS NOT NULL
            )
            SELECT
                cl.IDENTIFIER,
                cl.HIERARCHY_MODEL,
                cl.HIERARCHY_LEVEL,
                COALESCE(ak.DIVISION_ROOT, cid_div.DIVISION_ROOT, gpid_div.DIVISION_ROOT, 'Unknown') AS DIVISION,
                COUNT(*) AS TOTAL_CHANGES,
                COUNT(CASE WHEN cl.IS_VALIDATED = TRUE THEN 1 END) AS APPROVED_CHANGES,
                COUNT(CASE WHEN cl.IS_VALIDATED = FALSE THEN 1 END) AS REJECTED_CHANGES,
                CONVERT_TIMEZONE('{self.timezone}', MAX(cl.CHANGE_VALIDATION_TIMESTAMP)) AS LATEST_VALIDATION,
                LISTAGG(DISTINCT cl.VALIDATION_USER_EMAIL, ', ') AS VALIDATED_BY,
                LISTAGG(DISTINCT cl.USER_EMAIL, ', ') AS SUBMITTED_BY,
                -- Prioritize 'Excel Upload' over other types (MAX would pick 'Manual Entry' alphabetically)
                CASE
                    WHEN MAX(CASE WHEN cl.ASSESSMENT_TYPE = 'Excel Upload' THEN 1 ELSE 0 END) = 1 THEN 'Excel Upload'
                    ELSE MAX(cl.ASSESSMENT_TYPE)
                END AS ASSESSMENT_TYPE,
                MAX(cl.FILE_PATH) AS FILE_PATH
            FROM cl_base cl
            LEFT JOIN ass_keys ak
              ON  cl.HIERARCHY_MODEL = ak.HIERARCHY_MODEL
              AND cl.HIERARCHY_LEVEL = ak.HIERARCHY_LEVEL
              AND cl.IDENTIFIER      = ak.IDENTIFIER
            LEFT JOIN cid_divisions cid_div
              ON cl.HIERARCHY_MODEL = 'Offering Tree (CID)'
              AND cl.IDENTIFIER = cid_div.IDENTIFIER
            LEFT JOIN gpid_divisions gpid_div
              ON cl.HIERARCHY_MODEL = 'Product Line (GPID)'
              AND cl.IDENTIFIER = gpid_div.IDENTIFIER
            GROUP BY cl.IDENTIFIER, cl.HIERARCHY_MODEL, cl.HIERARCHY_LEVEL,
                     ak.DIVISION_ROOT, cid_div.DIVISION_ROOT, gpid_div.DIVISION_ROOT
            """

            # Add division filter to main results if specified
            # This filters AFTER the JOIN so we only show records matching the division
            if filter_division:
                query += f"""
            HAVING COALESCE(ak.DIVISION_ROOT, cid_div.DIVISION_ROOT, gpid_div.DIVISION_ROOT) = '{filter_division}'
            """

            # Get total count first (for pagination)
            count_query = f"SELECT COUNT(*) as TOTAL FROM ({query})"
            total_count_result = self.session.sql(count_query).to_pandas()
            total_count = int(total_count_result['TOTAL'].iloc[0]) if not total_count_result.empty else 0

            # Add ordering and pagination
            # IMPORTANT: ORDER BY must come BEFORE LIMIT to respect sort order
            sort_direction = "ASC" if sort_oldest_first else "DESC"
            query += f"""
            ORDER BY LATEST_VALIDATION {sort_direction}
            LIMIT {limit}
            OFFSET {offset}
            """

            result = self.session.sql(query).to_pandas()

            # Add overall status column
            if not result.empty:
                def get_status(row):
                    if row['REJECTED_CHANGES'] == 0:
                        return '✅ All Approved'
                    elif row['APPROVED_CHANGES'] == 0:
                        return '❌ All Rejected'
                    else:
                        return '⚠️ Mixed'

                result['OVERALL_STATUS'] = result.apply(get_status, axis=1)

            return result, total_count

        except Exception as e:
            st.error(f"Error fetching validated assessments summary: {str(e)}")
            return pd.DataFrame(), 0

    def get_validated_changes(self, show_approved: bool = True,
                             show_rejected: bool = True) -> pd.DataFrame:
        """Get validated (approved/rejected) changes - field level detail"""
        try:
            conditions = []
            if show_approved:
                conditions.append("IS_VALIDATED = TRUE")
            if show_rejected:
                conditions.append("IS_VALIDATED = FALSE")

            if not conditions:
                return pd.DataFrame()

            query = f"""
            SELECT
                CHANGE_ID,
                CHANGE_TIMESTAMP,
                USER_EMAIL,
                HIERARCHY_MODEL,
                HIERARCHY_LEVEL,
                IDENTIFIER,
                FIELD_UPDATED,
                OLD_VALUE,
                NEW_VALUE,
                USER_COMMENT,
                CONVERT_TIMEZONE('{self.timezone}', CHANGE_VALIDATION_TIMESTAMP) as CHANGE_VALIDATION_TIMESTAMP,
                VALIDATION_USER_EMAIL,
                IS_VALIDATED,
                VALIDATION_COMMENT,
                APPLIED_TO_MAIN,
                ASSESSMENT_TYPE,
                FILE_PATH
            FROM {self.change_log_table}
            WHERE ({' OR '.join(conditions)})
              AND IS_VALIDATED IS NOT NULL
            ORDER BY CHANGE_VALIDATION_TIMESTAMP DESC
            LIMIT 100
            """

            result = self.session.sql(query).to_pandas()

            # Convert JSON and format timestamps
            if not result.empty:
                for col in ['OLD_VALUE', 'NEW_VALUE']:
                    if col in result.columns:
                        result[col] = result[col].apply(self._format_json_value)

                # Format validation status
                result['Status'] = result['IS_VALIDATED'].map({
                    True: '✅ Approved',
                    False: '❌ Rejected'
                })

            return result

        except Exception as e:
            st.error(f"Error fetching validated changes: {str(e)}")
            return pd.DataFrame()

    def get_validated_changes_for_assessment(self, identifier: str, hierarchy_model: str) -> pd.DataFrame:
        """Get all validated changes for a specific assessment"""
        try:
            query = f"""
            SELECT
                CHANGE_ID,
                CHANGE_TIMESTAMP,
                USER_EMAIL,
                FIELD_UPDATED,
                OLD_VALUE,
                NEW_VALUE,
                USER_COMMENT,
                CONVERT_TIMEZONE('{self.timezone}', CHANGE_VALIDATION_TIMESTAMP) as CHANGE_VALIDATION_TIMESTAMP,
                VALIDATION_USER_EMAIL,
                IS_VALIDATED,
                VALIDATION_COMMENT,
                APPLIED_TO_MAIN,
                ASSESSMENT_TYPE
            FROM {self.change_log_table}
            WHERE IDENTIFIER = ?
              AND HIERARCHY_MODEL = ?
              AND IS_VALIDATED IS NOT NULL
            ORDER BY CHANGE_VALIDATION_TIMESTAMP DESC
            """

            result = self.session.sql(query, [identifier, hierarchy_model]).to_pandas()

            # Convert JSON and format timestamps
            if not result.empty:
                for col in ['OLD_VALUE', 'NEW_VALUE']:
                    if col in result.columns:
                        result[col] = result[col].apply(self._format_json_value)

                # Format validation status
                result['Status'] = result['IS_VALIDATED'].map({
                    True: '✅ Approved',
                    False: '❌ Rejected'
                })

            return result

        except Exception as e:
            st.error(f"Error fetching changes for assessment: {str(e)}")
            return pd.DataFrame()

    def validate_changes(self, change_ids: List[int],
                        approved: bool,
                        validation_comment: str = None) -> bool:
        """Validate (approve/reject) changes"""
        try:
            validator_email = st.session_state.get('username', 'Unknown')

            # Process in chunks to avoid SQL limits
            # Snowflake supports up to 16,384 parameters per query
            chunk_size = 10000  # Conservative chunk size to stay well below limit
            total_updated = 0

            for i in range(0, len(change_ids), chunk_size):
                chunk = change_ids[i:i+chunk_size]

                # Build IN clause for this chunk
                in_clause = ', '.join([str(id) for id in chunk])

                # Update this chunk directly
                query = f"""
                UPDATE {self.change_log_table}
                SET IS_VALIDATED = ?,
                    VALIDATION_USER_EMAIL = ?,
                    CHANGE_VALIDATION_TIMESTAMP = CURRENT_TIMESTAMP(),
                    VALIDATION_COMMENT = ?
                WHERE CHANGE_ID IN ({in_clause})
                AND IS_VALIDATED IS NULL
                """

                result = self.session.sql(query, [
                    approved,
                    validator_email,
                    validation_comment or ''
                ]).collect()

                # Track how many rows were updated
                if result:
                    total_updated += result[0][0] if len(result) > 0 and len(result[0]) > 0 else len(chunk)
                else:
                    total_updated += len(chunk)

            logger.info(f"Validated {total_updated} changes in {len(change_ids)//chunk_size + 1} chunks")

            # If approved, apply changes to main table
            if approved:
                self._apply_approved_changes(change_ids)

            # Log validation action
            logger.log_validation_workflow(
                action="APPROVED" if approved else "REJECTED",
                change_ids=change_ids,
                validator=validator_email,
                comment=validation_comment
            )

            return True

        except Exception as e:
            logger.error(f"Error validating changes", exception=e, change_ids=change_ids)
            st.error(f"Error validating changes: {str(e)}")
            return False

    def get_validation_verification_report(self, days_back: int = 7):
        """Get validation verification report showing if approved changes were applied correctly

        Returns DataFrame with columns:
        - IDENTIFIER
        - HIERARCHY_MODEL
        - HIERARCHY_LEVEL
        - VALIDATION_USER_EMAIL
        - CHANGE_VALIDATION_TIMESTAMP
        - TOTAL_CHANGES
        - APPLIED_CHANGES
        - NOT_APPLIED_CHANGES
        - STATUS (✅ All Applied, ⚠️ Partially Applied, ❌ None Applied)
        """
        try:
            query = f"""
            SELECT
                IDENTIFIER,
                HIERARCHY_MODEL,
                HIERARCHY_LEVEL,
                VALIDATION_USER_EMAIL,
                MAX(CHANGE_VALIDATION_TIMESTAMP) as CHANGE_VALIDATION_TIMESTAMP,
                COUNT(*) as TOTAL_CHANGES,
                SUM(CASE WHEN APPLIED_TO_MAIN = TRUE THEN 1 ELSE 0 END) as APPLIED_CHANGES,
                SUM(CASE WHEN APPLIED_TO_MAIN = FALSE THEN 1 ELSE 0 END) as NOT_APPLIED_CHANGES
            FROM {self.change_log_table}
            WHERE IS_VALIDATED = TRUE
              AND CHANGE_VALIDATION_TIMESTAMP >= DATEADD(day, -{days_back}, CURRENT_TIMESTAMP())
            GROUP BY IDENTIFIER, HIERARCHY_MODEL, HIERARCHY_LEVEL, VALIDATION_USER_EMAIL
            ORDER BY CHANGE_VALIDATION_TIMESTAMP DESC
            """

            df = self.session.sql(query).to_pandas()

            if df.empty:
                return df

            # Add status column
            def get_status(row):
                if row['NOT_APPLIED_CHANGES'] == 0:
                    return '✅ All Applied'
                elif row['APPLIED_CHANGES'] == 0:
                    return '❌ None Applied'
                else:
                    return '⚠️ Partially Applied'

            df['STATUS'] = df.apply(get_status, axis=1)

            return df

        except Exception as e:
            logger.error(f"Error getting validation verification report", exception=e)
            st.error(f"Error getting validation verification report: {str(e)}")
            return None

    def get_validation_verification_details(self, identifier: str, hierarchy_model: str, hierarchy_level: str):
        """Get detailed verification for a specific identifier

        Returns dict with:
        - changes_df: DataFrame of all changes with APPLIED_TO_MAIN status
        - assessment_exists: Boolean if record exists in assessment table
        - assessment_df: DataFrame with assessment record details
        """
        try:
            # Get all changes for this identifier
            query = f"""
            SELECT
                CHANGE_ID,
                FIELD_UPDATED,
                NEW_VALUE,
                APPLIED_TO_MAIN,
                CHANGE_VALIDATION_TIMESTAMP,
                VALIDATION_USER_EMAIL
            FROM {self.change_log_table}
            WHERE IDENTIFIER = ?
              AND HIERARCHY_MODEL = ?
              AND HIERARCHY_LEVEL = ?
              AND IS_VALIDATED = TRUE
            ORDER BY CHANGE_VALIDATION_TIMESTAMP DESC, FIELD_UPDATED
            """

            changes_df = self.session.sql(query, [identifier, hierarchy_model, hierarchy_level]).to_pandas()

            # Determine identifier column
            if hierarchy_model == "Offering Tree (CID)":
                id_column = '"CID"'
            else:  # Product Line (GPID)
                if hierarchy_level == "GP ID":
                    id_column = '"GP ID"'
                elif hierarchy_level == "Product Line 3":
                    id_column = '"Product Line 3 Code"'
                elif hierarchy_level == "Product Line 2":
                    id_column = '"Product Line 2 Code"'
                elif hierarchy_level == "Product Line 1":
                    id_column = '"Product Line 1 Code"'
                elif hierarchy_level == "Product Group":
                    id_column = '"Product Group"'
                else:
                    id_column = '"GP ID"'

            # Query assessment table to verify values
            assessment_query = f"""
            SELECT
                {id_column} as IDENTIFIER,
                "HIERARCHY_MODEL",
                "APPROVAL_STATUS",
                "MODIFICATION_TYPE",
                "LAST_MODIFIED",
                "ASSESSED_BY"
            FROM {self.assessment_table}
            WHERE {id_column} = ?
              AND "HIERARCHY_MODEL" = ?
            LIMIT 5
            """

            assessment_df = self.session.sql(assessment_query, [identifier, hierarchy_model]).to_pandas()

            return {
                'changes_df': changes_df,
                'assessment_exists': not assessment_df.empty,
                'assessment_df': assessment_df,
                'total_changes': len(changes_df),
                'applied_count': changes_df[changes_df['APPLIED_TO_MAIN'] == True].shape[0],
                'not_applied_count': changes_df[changes_df['APPLIED_TO_MAIN'] == False].shape[0]
            }

        except Exception as e:
            logger.error(f"Error getting validation verification details", exception=e)
            return None

    def get_stuck_approved_changes_by_identifier(self):
        """Get list of identifiers with stuck approved changes (for admin selection)

        Returns DataFrame with columns:
        - IDENTIFIER
        - HIERARCHY_MODEL
        - HIERARCHY_LEVEL
        - TOTAL_CHANGES
        - VALIDATED_DATE
        """
        try:
            query = f"""
            SELECT
                IDENTIFIER,
                HIERARCHY_MODEL,
                HIERARCHY_LEVEL,
                COUNT(*) as TOTAL_CHANGES,
                MAX(CHANGE_VALIDATION_TIMESTAMP) as VALIDATED_DATE
            FROM {self.change_log_table}
            WHERE IS_VALIDATED = TRUE
              AND APPLIED_TO_MAIN = FALSE
            GROUP BY IDENTIFIER, HIERARCHY_MODEL, HIERARCHY_LEVEL
            ORDER BY VALIDATED_DATE DESC
            """

            return self.session.sql(query).to_pandas()

        except Exception as e:
            logger.error(f"Error getting stuck approved changes by identifier", exception=e)
            return None

    def get_assessments_for_deletion(self, hierarchy_level: str = None, division: str = None,
                                       approval_status: str = None, identifier_search: str = None,
                                       limit: int = 1000):
        """Get list of assessments available for deletion (admin only)

        Args:
            hierarchy_level: Filter by hierarchy level (e.g., 'GP ID', 'Product Line 3')
            division: Filter by division
            approval_status: Filter by approval status
            identifier_search: Search for specific identifier
            limit: Maximum number of results (default 1000 to prevent data overload)

        Returns DataFrame with columns:
        - IDENTIFIER
        - HIERARCHY_MODEL
        - HIERARCHY_LEVEL
        - DIVISION
        - ASSESSMENT_DATE
        - ASSESSED_BY
        - APPROVAL_STATUS
        - RECORD_COUNT (number of records that will be deleted)
        """
        try:
            # Build WHERE clause
            where_conditions = []

            if hierarchy_level and hierarchy_level != 'All':
                if hierarchy_level == 'GP ID':
                    where_conditions.append('"GP ID" IS NOT NULL')
                elif hierarchy_level == 'CID':
                    where_conditions.append('"CID" IS NOT NULL')
                elif hierarchy_level == 'Product Line 3':
                    where_conditions.append('"Product Line 3 Code" IS NOT NULL')
                elif hierarchy_level == 'Product Line 2':
                    where_conditions.append('"Product Line 2 Code" IS NOT NULL')
                elif hierarchy_level == 'Product Line 1':
                    where_conditions.append('"Product Line 1 Code" IS NOT NULL')
                elif hierarchy_level == 'Product Group':
                    where_conditions.append('"Product Group" IS NOT NULL')

            if division and division != 'All':
                where_conditions.append(f"COALESCE(TEMP_DIVISION, \"Division\") = '{division}'")

            if approval_status and approval_status != 'All':
                where_conditions.append(f"\"APPROVAL_STATUS\" = '{approval_status}'")

            if identifier_search:
                where_conditions.append(
                    f"(\"GP ID\" LIKE '%{identifier_search}%' OR "
                    f"\"CID\" LIKE '%{identifier_search}%' OR "
                    f"\"Product Line 3 Code\" LIKE '%{identifier_search}%' OR "
                    f"\"Product Line 2 Code\" LIKE '%{identifier_search}%' OR "
                    f"\"Product Line 1 Code\" LIKE '%{identifier_search}%' OR "
                    f"\"Product Group\" LIKE '%{identifier_search}%')"
                )

            where_clause = "WHERE " + " AND ".join(where_conditions) if where_conditions else ""

            query = f"""
            SELECT
                COALESCE("GP ID", "CID", "Product Line 3 Code", "Product Line 2 Code",
                         "Product Line 1 Code", "Product Group") as IDENTIFIER,
                "HIERARCHY_MODEL",
                CASE
                    WHEN "GP ID" IS NOT NULL THEN 'GP ID'
                    WHEN "CID" IS NOT NULL THEN 'CID'
                    WHEN "Product Line 3 Code" IS NOT NULL THEN 'Product Line 3'
                    WHEN "Product Line 2 Code" IS NOT NULL THEN 'Product Line 2'
                    WHEN "Product Line 1 Code" IS NOT NULL THEN 'Product Line 1'
                    WHEN "Product Group" IS NOT NULL THEN 'Product Group'
                    ELSE 'Unknown'
                END as HIERARCHY_LEVEL,
                COALESCE(TEMP_DIVISION, "Division") as DIVISION,
                "ASSESSMENT_DATE",
                "ASSESSED_BY",
                "APPROVAL_STATUS",
                COUNT(*) as RECORD_COUNT
            FROM {self.assessment_table}
            {where_clause}
            GROUP BY
                IDENTIFIER,
                "HIERARCHY_MODEL",
                HIERARCHY_LEVEL,
                DIVISION,
                "ASSESSMENT_DATE",
                "ASSESSED_BY",
                "APPROVAL_STATUS"
            ORDER BY "ASSESSMENT_DATE" DESC NULLS LAST
            LIMIT {limit}
            """

            return self.session.sql(query).to_pandas()

        except Exception as e:
            logger.error(f"Error getting assessments for deletion", exception=e)
            st.error(f"Error loading assessments: {str(e)}")
            return None

    def delete_assessments_for_identifiers(self, identifiers: List[dict], delete_changelog: bool = False) -> dict:
        """Delete assessments for specific identifiers

        Args:
            identifiers: List of dicts with keys: IDENTIFIER, HIERARCHY_MODEL, HIERARCHY_LEVEL
            delete_changelog: If True, also delete related changelog entries

        Returns:
            dict with keys: success (bool), deleted_count (int), message (str)
        """
        try:
            total_deleted = 0

            for id_info in identifiers:
                identifier = id_info['IDENTIFIER']
                hierarchy_model = id_info['HIERARCHY_MODEL']
                hierarchy_level = id_info['HIERARCHY_LEVEL']

                # Determine identifier column
                if hierarchy_model == "Offering Tree (CID)":
                    id_column = '"CID"'
                else:  # Product Line (GPID)
                    if hierarchy_level == "GP ID":
                        id_column = '"GP ID"'
                    elif hierarchy_level == "Product Line 3":
                        id_column = '"Product Line 3 Code"'
                    elif hierarchy_level == "Product Line 2":
                        id_column = '"Product Line 2 Code"'
                    elif hierarchy_level == "Product Line 1":
                        id_column = '"Product Line 1 Code"'
                    elif hierarchy_level == "Product Group":
                        id_column = '"Product Group"'
                    else:
                        id_column = '"GP ID"'

                # Count records to be deleted
                count_query = f"""
                SELECT COUNT(*) as count
                FROM {self.assessment_table}
                WHERE {id_column} = ?
                  AND "HIERARCHY_MODEL" = ?
                """

                count_result = self.session.sql(count_query, [identifier, hierarchy_model]).collect()
                records_to_delete = count_result[0]['COUNT'] if count_result else 0

                # Delete from assessments table
                delete_query = f"""
                DELETE FROM {self.assessment_table}
                WHERE {id_column} = ?
                  AND "HIERARCHY_MODEL" = ?
                """

                self.session.sql(delete_query, [identifier, hierarchy_model]).collect()
                total_deleted += records_to_delete

                logger.info(f"Deleted {records_to_delete} assessment records for {identifier}")

                # Optionally delete changelog entries
                if delete_changelog:
                    changelog_delete_query = f"""
                    DELETE FROM {self.change_log_table}
                    WHERE IDENTIFIER = ?
                      AND HIERARCHY_MODEL = ?
                      AND HIERARCHY_LEVEL = ?
                    """

                    changelog_result = self.session.sql(changelog_delete_query, [
                        identifier,
                        hierarchy_model,
                        hierarchy_level
                    ]).collect()

                    logger.info(f"Deleted changelog entries for {identifier}")

            return {
                'success': True,
                'deleted_count': total_deleted,
                'message': f"Successfully deleted {total_deleted} assessment record(s) for {len(identifiers)} identifier(s)"
            }

        except Exception as e:
            error_msg = f"Error deleting assessments: {str(e)}"
            logger.error(error_msg, exception=e)
            return {
                'success': False,
                'deleted_count': 0,
                'message': error_msg
            }

    def apply_approved_changes_for_identifiers(self, identifiers: List[dict]) -> bool:
        """Apply approved changes for specific identifiers only

        Args:
            identifiers: List of dicts with keys: IDENTIFIER, HIERARCHY_MODEL, HIERARCHY_LEVEL

        Returns:
            True if successful, False otherwise
        """
        try:
            all_change_ids = []

            for id_info in identifiers:
                query = f"""
                SELECT CHANGE_ID
                FROM {self.change_log_table}
                WHERE IS_VALIDATED = TRUE
                  AND APPLIED_TO_MAIN = FALSE
                  AND IDENTIFIER = ?
                  AND HIERARCHY_MODEL = ?
                  AND HIERARCHY_LEVEL = ?
                """

                result = self.session.sql(query, [
                    id_info['IDENTIFIER'],
                    id_info['HIERARCHY_MODEL'],
                    id_info['HIERARCHY_LEVEL']
                ]).to_pandas()

                if not result.empty:
                    all_change_ids.extend(result['CHANGE_ID'].tolist())

            if not all_change_ids:
                st.warning("No stuck changes found for selected identifiers")
                return True

            st.info(f"Applying {len(all_change_ids)} approved changes for {len(identifiers)} identifier(s)...")

            # Apply the changes
            self._apply_approved_changes(all_change_ids)

            return True

        except Exception as e:
            st.error(f"Error applying changes for selected identifiers: {str(e)}")
            logger.error(f"Error applying changes for selected identifiers", exception=e)
            return False

    def _apply_approved_changes(self, change_ids: List[int]):
        """Apply approved changes to main assessment table"""
        try:
            # Process in chunks to avoid SQL IN clause limits
            chunk_size = 10000
            all_changes = []

            for i in range(0, len(change_ids), chunk_size):
                chunk = change_ids[i:i+chunk_size]
                in_clause = ', '.join([str(id) for id in chunk])

                # Get approved changes to apply for this chunk
                changes_query = f"""
                SELECT cl.CHANGE_ID, cl.HIERARCHY_MODEL, cl.HIERARCHY_LEVEL, cl.IDENTIFIER,
                       cl.FIELD_UPDATED, cl.NEW_VALUE
                FROM {self.change_log_table} cl
                WHERE cl.CHANGE_ID IN ({in_clause})
                AND cl.IS_VALIDATED = TRUE
                AND cl.APPLIED_TO_MAIN = FALSE
                ORDER BY cl.CHANGE_TIMESTAMP ASC
                """

                chunk_df = self.session.sql(changes_query).to_pandas()
                if not chunk_df.empty:
                    all_changes.append(chunk_df)

            # Combine all chunks
            if not all_changes:
                st.info("No changes to apply")
                return

            changes_df = pd.concat(all_changes, ignore_index=True)

            if changes_df.empty:
                st.info("No changes to apply")
                return

            # Group changes by identifier and hierarchy to batch updates
            grouped_changes = changes_df.groupby(['HIERARCHY_MODEL', 'HIERARCHY_LEVEL', 'IDENTIFIER'])

            successful_updates = 0
            failed_updates = 0

            # Create progress tracking for per-identifier MERGEs
            total_identifiers = len(grouped_changes)
            progress_container = st.empty()

            # PERFORMANCE OPTIMIZATION: Batch lookup GPID levels in ONE query instead of per-identifier
            # This reduces N queries to 1 query for GPID hierarchy
            gpid_level_cache = {}
            gpid_identifiers = changes_df[changes_df['HIERARCHY_MODEL'] == 'Product Line (GPID)']['IDENTIFIER'].unique().tolist()

            if gpid_identifiers:
                # Build batch query to get levels for all GPID identifiers at once
                # Process in chunks to avoid query limits
                for i in range(0, len(gpid_identifiers), 500):
                    batch = gpid_identifiers[i:i+500]
                    placeholders = ', '.join(['?' for _ in batch])
                    batch_level_query = f"""
                    SELECT
                        COALESCE(GP_ID, PL3_CODE, PL2_CODE, PL1_CODE, PRODUCT_GROUP) as IDENTIFIER,
                        CASE
                            WHEN GP_ID IN ({placeholders}) THEN 'GP ID'
                            WHEN PL3_CODE IN ({placeholders}) THEN 'Product Line 3'
                            WHEN PL2_CODE IN ({placeholders}) THEN 'Product Line 2'
                            WHEN PL1_CODE IN ({placeholders}) THEN 'Product Line 1'
                            WHEN PRODUCT_GROUP IN ({placeholders}) THEN 'Product Group'
                            ELSE 'Unknown'
                        END as ACTUAL_LEVEL
                    FROM PERSISTENT_CIRCULARITY.V_GPID_DIMENSION
                    WHERE GP_ID IN ({placeholders})
                       OR PL3_CODE IN ({placeholders})
                       OR PL2_CODE IN ({placeholders})
                       OR PL1_CODE IN ({placeholders})
                       OR PRODUCT_GROUP IN ({placeholders})
                    """
                    # Each placeholder group needs the batch repeated
                    batch_params = batch * 10  # 5 CASE conditions + 5 WHERE conditions
                    try:
                        level_result = self.session.sql(batch_level_query, batch_params).to_pandas()
                        for _, row in level_result.iterrows():
                            gpid_level_cache[row['IDENTIFIER']] = row['ACTUAL_LEVEL']
                    except Exception as e:
                        logger.warning(f"Batch GPID level lookup failed, will use per-identifier fallback", exception=e)

                if gpid_level_cache:
                    logger.info(f"Batch GPID level lookup cached {len(gpid_level_cache)} identifiers")

            # Determine if we should show verbose debug (only for small batches)
            show_verbose_debug = total_identifiers <= 10
            effective_is_admin = st.session_state.get('effective_is_admin', False)

            for idx, ((hierarchy_model, hierarchy_level, identifier), group) in enumerate(grouped_changes, 1):
                # Show progress less frequently for large batches (every 10 items or 10%)
                if total_identifiers > 50:
                    if idx % max(1, total_identifiers // 10) == 0 or idx == total_identifiers:
                        progress_container.info(f"⚙️ Applying changes: {idx}/{total_identifiers} identifiers ({int(idx/total_identifiers*100)}%)")
                else:
                    progress_container.info(f"⚙️ Applying changes: Processing {idx}/{total_identifiers} identifiers... ({identifier})")
                try:
                    # Build UPDATE statement for this identifier
                    # Use dictionary to deduplicate fields (keep latest value for each field)
                    field_updates = {}

                    # Field name corrections for historical data with incorrect column names
                    field_name_corrections = {
                        'ABB_EcoSolutions': 'ABB EcoSolutions',
                    }

                    # Fields to skip (don't exist in database, legacy/invalid data)
                    fields_to_skip = {
                        'Sourcing_Show_On_Website',
                    }

                    for _, change in group.iterrows():
                        field_name = change['FIELD_UPDATED']

                        # Skip fields that don't exist in the database
                        if field_name in fields_to_skip:
                            logger.warning(f"Skipping invalid field '{field_name}' for {identifier}")
                            continue

                        # Apply field name corrections if needed
                        field_name = field_name_corrections.get(field_name, field_name)
                        new_value = change['NEW_VALUE']

                        # Parse JSON value if needed
                        try:
                            # Handle None/null/NaN values - convert to actual None
                            # Also handle quoted versions like '"None"' or '"null"'
                            none_values = {None, 'null', 'None', '', 'none', 'NULL', '"None"', '"null"', '"none"', '"NULL"', "'None'", "'null'", 'NaN', 'nan', 'NAN', '"NaN"', '"nan"'}

                            # Check for NaN float values first (math.isnan only works on floats)
                            if isinstance(new_value, float) and math.isnan(new_value):
                                parsed_value = None
                            elif new_value in none_values or (isinstance(new_value, str) and new_value.strip().lower() in ('none', 'null', '', 'nan')):
                                parsed_value = None
                            elif isinstance(new_value, str) and new_value.startswith(('\"', '[', '{')):
                                parsed_value = json.loads(new_value)
                                # Check if parsed JSON value is None/null/NaN string
                                if parsed_value in none_values or (isinstance(parsed_value, str) and parsed_value.strip().lower() in ('none', 'null', '', 'nan')):
                                    parsed_value = None
                                # Check if parsed value is a NaN float
                                elif isinstance(parsed_value, float) and math.isnan(parsed_value):
                                    parsed_value = None
                            else:
                                parsed_value = new_value
                                # Final NaN check for numeric values
                                if isinstance(parsed_value, float) and math.isnan(parsed_value):
                                    parsed_value = None

                            # Handle European number format (e.g., '39.010,162.56' -> 39010162.56)
                            # Pattern: dots as thousands separator, comma as decimal
                            if parsed_value and isinstance(parsed_value, str):
                                # Check if it looks like European number format (has dots AND comma)
                                if '.' in parsed_value and ',' in parsed_value:
                                    # European format: remove dots (thousands), replace comma with dot (decimal)
                                    try:
                                        cleaned = parsed_value.replace('.', '').replace(',', '.')
                                        parsed_value = float(cleaned)
                                    except ValueError:
                                        pass  # Not a number, keep original
                                # Handle malformed format with multiple dots (e.g., '1.442.934.97')
                                # This is dots as thousands separator with dot also as decimal (inconsistent)
                                # Last dot is decimal, others are thousands separators
                                elif parsed_value.count('.') > 1:
                                    try:
                                        # Find last dot position (decimal separator)
                                        last_dot = parsed_value.rfind('.')
                                        # Remove all dots before the last one (thousands separators)
                                        integer_part = parsed_value[:last_dot].replace('.', '')
                                        decimal_part = parsed_value[last_dot+1:]
                                        cleaned = f"{integer_part}.{decimal_part}"
                                        parsed_value = float(cleaned)
                                    except ValueError:
                                        pass  # Not a number, keep original
                        except (json.JSONDecodeError, ValueError, TypeError) as e:
                            logger.warning(f"Failed to parse JSON value for field {field_name}", exception=e, value=str(new_value)[:100])
                            parsed_value = new_value
                            # Final check: if parsed_value is still a None-like or NaN string, convert to actual None
                            if isinstance(parsed_value, str) and parsed_value.strip().lower() in ('none', 'null', '', 'nan'):
                                parsed_value = None
                            # Check for NaN float
                            elif isinstance(parsed_value, float) and math.isnan(parsed_value):
                                parsed_value = None

                        # Normalize KPI values to integer 0/1 using robust conversion
                        # Handles bool, string "true"/"false", integer, float representations
                        if field_name.startswith('KPI') or field_name.endswith(('_1', '_2', '_3', '_4', '_5')):
                            normalized = normalize_kpi_value(parsed_value)
                            if normalized is not None and normalized != parsed_value:
                                logger.info(f"Normalized KPI value for {field_name}", original=new_value, parsed=parsed_value, normalized=normalized)
                                parsed_value = normalized

                        # Store/overwrite field update (latest value wins)
                        field_updates[field_name] = parsed_value

                    # Build SET clauses and values from deduplicated fields
                    # CRITICAL: Snowpark converts Python None to string 'None' in parameterized queries
                    # For NULL values, use explicit NULL in SQL instead of parameter binding
                    set_clauses = []
                    values = []
                    for field_name, parsed_value in field_updates.items():
                        if parsed_value is None:
                            # Use explicit NULL in SQL for None values
                            set_clauses.append(f'"{field_name}" = NULL')
                        else:
                            set_clauses.append(f'"{field_name}" = ?')
                            values.append(parsed_value)

                    # Determine identifier column - check which column contains this identifier value
                    # NOTE: hierarchy_level from changelog indicates where Excel was uploaded (e.g., 'Product Line 3')
                    # But identifier might be at GP ID level (child of PL3)
                    # We need to query the dimension to find which level this specific identifier belongs to

                    # Initialize id_column with safe default to prevent UnboundLocalError
                    id_column = '"GP ID"'  # Default fallback

                    if hierarchy_model == "Offering Tree (CID)":
                        # CRITICAL FIX: For CID hierarchy, ALWAYS use "CID" column
                        # Unlike GPID where different identifiers go in different columns,
                        # CID identifiers are ALWAYS stored in the "CID" column.
                        # The CID_LEVEL_X columns contain parent hierarchy codes (often NULL),
                        # NOT the CID identifier itself. This was discovered in Dec 2025 when
                        # fixing Validation History (commit 23da1b2) but not applied here.
                        id_column = '"CID"'
                        actual_identifier_level = hierarchy_level
                    else:  # Product Line (GPID)
                        # PERFORMANCE: Use cached level lookup instead of per-identifier query
                        # Cache was populated in batch at the start of _apply_approved_changes
                        if identifier in gpid_level_cache:
                            actual_identifier_level = gpid_level_cache[identifier]
                        else:
                            # Fallback: query dimension if not in cache (shouldn't happen often)
                            level_check_query = f"""
                            SELECT
                                CASE
                                    WHEN GP_ID = ? THEN 'GP ID'
                                    WHEN PL3_CODE = ? THEN 'Product Line 3'
                                    WHEN PL2_CODE = ? THEN 'Product Line 2'
                                    WHEN PL1_CODE = ? THEN 'Product Line 1'
                                    WHEN PRODUCT_GROUP = ? THEN 'Product Group'
                                    ELSE 'Unknown'
                                END as ACTUAL_LEVEL
                            FROM PERSISTENT_CIRCULARITY.V_GPID_DIMENSION
                            WHERE GP_ID = ? OR PL3_CODE = ? OR PL2_CODE = ?
                               OR PL1_CODE = ? OR PRODUCT_GROUP = ?
                            LIMIT 1
                            """
                            level_check_params = [identifier] * 10
                            level_result = self.session.sql(level_check_query, level_check_params).to_pandas()

                            if not level_result.empty:
                                actual_identifier_level = level_result.iloc[0]['ACTUAL_LEVEL']
                            else:
                                actual_identifier_level = hierarchy_level

                        # Set id_column based on actual level
                        if actual_identifier_level == "GP ID":
                            id_column = '"GP ID"'
                        elif actual_identifier_level == "Product Line 3":
                            id_column = '"Product Line 3 Code"'
                        elif actual_identifier_level == "Product Line 2":
                            id_column = '"Product Line 2 Code"'
                        elif actual_identifier_level == "Product Line 1":
                            id_column = '"Product Line 1 Code"'
                        elif actual_identifier_level == "Product Group":
                            id_column = '"Product Group"'
                        else:
                            id_column = '"GP ID"'  # Default fallback

                    # Determine if this is an inherited assessment
                    # If hierarchy_level (from changelog/Excel upload) != actual_identifier_level → Inherited
                    # Example: Excel uploaded at PL3 but applying to GP ID → Inherited
                    is_inherited = (hierarchy_level != actual_identifier_level)
                    assessment_status_value = 'Inherited' if is_inherited else 'Direct'
                    identifier_level_value = hierarchy_level  # Track original upload level

                    username = st.session_state.get('username', 'System')

                    # CRITICAL FIX: For parent-level changes (PL3, PL2, PL1, Product Group),
                    # use UPDATE to propagate to ALL child GP IDs, not MERGE which may not work correctly
                    is_parent_level = actual_identifier_level in ['Product Line 3', 'Product Line 2', 'Product Line 1', 'Product Group']

                    if is_parent_level and hierarchy_model == "Product Line (GPID)":
                        # Parent-level change: UPDATE all GP IDs that have this parent code
                        # This ensures data propagates to all 1000+ child GP IDs

                        update_query = f"""
                        UPDATE {self.assessment_table}
                        SET {', '.join(set_clauses)},
                            ASSESSMENT_DATE = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ,
                            ASSESSED_BY = ?,
                            LAST_MODIFIED = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ,
                            MODIFIED_BY = ?,
                            MODIFICATION_TYPE = 'VALIDATION_APPROVED',
                            APPROVAL_STATUS = 'APPROVED',
                            CONFIRMED_BY = ?,
                            CONFIRMED_AT = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ,
                            ASSESSMENT_STATUS = 'Inherited',
                            IDENTIFIER_LEVEL = ?,
                            ASSESSMENT_HIERARCHY_LEVEL = ?
                        WHERE {id_column} = ?
                          AND HIERARCHY_MODEL = ?
                        """

                        # Parameters: field values + tracking fields + WHERE clause
                        update_params = values + [username, username, username, identifier_level_value, identifier_level_value, identifier, hierarchy_model]

                        # Execute UPDATE
                        try:
                            self.session.sql(update_query, update_params).collect()

                            # Verify how many rows were updated
                            count_query = f"""
                            SELECT COUNT(*) as cnt
                            FROM {self.assessment_table}
                            WHERE {id_column} = ?
                              AND HIERARCHY_MODEL = ?
                            """
                            count_result = self.session.sql(count_query, [identifier, hierarchy_model]).collect()
                            rows_affected = count_result[0]['CNT'] if count_result else 0

                            if rows_affected > 0:
                                successful_updates += len(group)
                                if effective_is_admin and show_verbose_debug:
                                    st.success(f"✅ Parent-level UPDATE: {identifier} propagated to {rows_affected} GP ID records")
                            else:
                                failed_updates += len(group)
                                logger.warning(f"Parent-level UPDATE for {identifier} affected 0 rows",
                                             hierarchy_level=hierarchy_level, id_column=id_column)
                                if effective_is_admin:
                                    st.warning(f"⚠️ Parent-level UPDATE for {identifier} affected 0 rows")
                        except Exception as update_error:
                            error_msg = f"Failed to update parent-level {identifier}: {str(update_error)}"
                            logger.error(error_msg, exception=update_error)
                            if effective_is_admin:
                                st.error(f"❌ {error_msg}")
                            failed_updates += len(group)

                        # Skip the MERGE logic below for parent-level changes
                        continue

                    # Build MERGE statement (UPDATE if exists, INSERT if missing)
                    # This handles GP ID level and CID changes

                    # Build INSERT columns and values for WHEN NOT MATCHED
                    insert_columns = [id_column, '"HIERARCHY_MODEL"']
                    insert_values = ['?', '?']
                    insert_params = [identifier, hierarchy_model]

                    # Add all field updates to INSERT
                    # CRITICAL: Handle NULL values same as UPDATE - use explicit NULL, not parameterized
                    # Snowpark converts Python None to string 'None' which causes numeric column errors
                    for field_name, parsed_value in field_updates.items():
                        insert_columns.append(f'"{field_name}"')
                        if parsed_value is None:
                            insert_values.append('NULL')  # Explicit NULL in SQL
                        else:
                            insert_values.append('?')
                            insert_params.append(parsed_value)

                    # Add tracking fields to INSERT
                    insert_columns.extend([
                        '"ASSESSMENT_DATE"', '"ASSESSED_BY"',
                        '"LAST_MODIFIED"', '"MODIFIED_BY"',
                        '"MODIFICATION_TYPE"', '"APPROVAL_STATUS"',
                        '"CONFIRMED_BY"', '"CONFIRMED_AT"',
                        '"ASSESSMENT_STATUS"', '"IDENTIFIER_LEVEL"'
                    ])
                    insert_values.extend([
                        'CONVERT_TIMEZONE(\'UTC\', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ', '?',
                        'CONVERT_TIMEZONE(\'UTC\', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ', '?',
                        '?', '?',
                        '?', 'CONVERT_TIMEZONE(\'UTC\', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ',
                        '?', '?'
                    ])
                    insert_params.extend([username, username, 'VALIDATION_APPROVED', 'APPROVED', username, assessment_status_value, identifier_level_value])

                    # Build MERGE query (for GP ID level and CID changes only)
                    merge_query = f"""
                    MERGE INTO {self.assessment_table} AS target
                    USING (SELECT ? AS identifier, ? AS hierarchy_model) AS source
                    ON target.{id_column} = source.identifier
                       AND target.HIERARCHY_MODEL = source.hierarchy_model
                    WHEN MATCHED THEN
                        UPDATE SET {', '.join(set_clauses)},
                            ASSESSMENT_DATE = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ,
                            ASSESSED_BY = ?,
                            LAST_MODIFIED = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ,
                            MODIFIED_BY = ?,
                            MODIFICATION_TYPE = 'VALIDATION_APPROVED',
                            APPROVAL_STATUS = 'APPROVED',
                            CONFIRMED_BY = ?,
                            CONFIRMED_AT = CONVERT_TIMEZONE('UTC', CURRENT_TIMESTAMP())::TIMESTAMP_NTZ,
                            ASSESSMENT_STATUS = ?,
                            IDENTIFIER_LEVEL = ?
                    WHEN NOT MATCHED THEN
                        INSERT ({', '.join(insert_columns)})
                        VALUES ({', '.join(insert_values)})
                    """

                    # Combine parameters: source identifier, source hierarchy_model, UPDATE params (field values, ASSESSED_BY, MODIFIED_BY, CONFIRMED_BY, ASSESSMENT_STATUS, IDENTIFIER_LEVEL), INSERT params
                    merge_params = [identifier, hierarchy_model] + values + [username, username, username, assessment_status_value, identifier_level_value] + insert_params

                    # Define check query for post-MERGE verification
                    check_query = f"""
                    SELECT {id_column} as IDENTIFIER, IDENTIFIER_SOURCE
                    FROM {self.assessment_table}
                    WHERE {id_column} = ? AND HIERARCHY_MODEL = ?
                    """

                    # PERFORMANCE: Only run pre-MERGE check for verbose debug (small batches)
                    existed_before = False
                    identifier_source = None
                    if effective_is_admin and show_verbose_debug:
                        pre_merge = self.session.sql(check_query, [identifier, hierarchy_model]).to_pandas()
                        existed_before = not pre_merge.empty
                        if existed_before:
                            identifier_source = pre_merge.iloc[0]['IDENTIFIER_SOURCE']

                    # Execute the MERGE
                    result = self.session.sql(merge_query, merge_params).collect()

                    # PERFORMANCE: Skip post-MERGE verification for large batches
                    # Trust MERGE succeeded unless we get an exception
                    if total_identifiers <= 50:
                        # Small batch: verify each MERGE
                        post_merge_check = self.session.sql(check_query, [identifier, hierarchy_model]).collect()
                        rows_affected = 1 if post_merge_check and len(post_merge_check) > 0 else 0
                    else:
                        # Large batch: assume success (exceptions would be caught)
                        rows_affected = 1

                    if rows_affected > 0:
                        successful_updates += len(group)
                    else:
                        # MERGE didn't affect any rows - match condition failed
                        logger.warning(f"MERGE for {identifier} matched 0 rows", hierarchy_model=hierarchy_model, hierarchy_level=hierarchy_level, id_column=id_column)
                        failed_updates += len(group)
                        if effective_is_admin:
                            st.warning(f"⚠️ MERGE for {identifier} matched 0 rows (match condition failed)")

                    # ADMIN DEBUG: Show detailed info only for small batches (<=10 identifiers)
                    if effective_is_admin and show_verbose_debug:
                        with st.expander(f"🔧 [ADMIN ONLY] MERGE Execution: {identifier}", expanded=False):
                            st.write(f"**Identifier:** {identifier}")
                            st.write(f"**Hierarchy:** {hierarchy_model} / {hierarchy_level}")
                            st.write(f"**Fields updated:** {len(field_updates)}")

                            if existed_before:
                                st.success(f"✅ MERGE: UPDATE path (record existed)")
                                st.write(f"Previous IDENTIFIER_SOURCE: {identifier_source}")
                            else:
                                st.warning(f"⚠️ MERGE: INSERT path (no existing record)")

                            if rows_affected > 0:
                                st.success("✅ Record confirmed in table after MERGE")
                            else:
                                st.error("❌ Record NOT found after MERGE!")

                except Exception as update_error:
                    error_msg = f"Failed to update {identifier}: {str(update_error)}"
                    logger.error(f"MERGE exception for {identifier}", exception=update_error, hierarchy_model=hierarchy_model, hierarchy_level=hierarchy_level, id_column=id_column)
                    st.error(f"❌ {error_msg}")

                    # Store error in session state so it persists after rerun
                    if 'merge_errors' not in st.session_state:
                        st.session_state.merge_errors = []
                    st.session_state.merge_errors.append({
                        'identifier': identifier,
                        'error': str(update_error),
                        'hierarchy': f"{hierarchy_model} / {hierarchy_level}",
                        'timestamp': datetime.now().isoformat()
                    })

                    failed_updates += len(group)
                    continue

            # Clear progress indicator
            progress_container.empty()

            # Mark changes as applied in change log using chunked updates
            if successful_updates > 0:
                for i in range(0, len(change_ids), chunk_size):
                    chunk = change_ids[i:i+chunk_size]
                    in_clause = ', '.join([str(id) for id in chunk])

                    mark_applied_query = f"""
                    UPDATE {self.change_log_table}
                    SET APPLIED_TO_MAIN = TRUE
                    WHERE CHANGE_ID IN ({in_clause})
                    """
                    self.session.sql(mark_applied_query).collect()

                logger.info(f"Applied approved changes to main table", successful_count=successful_updates, failed_count=failed_updates)
                st.success(f"✅ Successfully applied {successful_updates} changes to T_CIRCULARITY_ASSESSMENTS")

            if failed_updates > 0:
                st.error(f"❌ Failed to apply {failed_updates} changes")

        except Exception as e:
            logger.error(f"Error applying changes to main table", exception=e, change_ids=change_ids)
            st.error(f"Error applying changes to main table: {str(e)}")

    def _format_json_value(self, value):
        """Format JSON value for display"""
        if pd.isna(value):
            return ""

        if isinstance(value, str):
            if value == 'null':
                return ""
            try:
                parsed = json.loads(value)
                if isinstance(parsed, dict):
                    return json.dumps(parsed, indent=2)
                elif isinstance(parsed, list):
                    return ', '.join(str(v) for v in parsed)
                else:
                    return str(parsed)
            except (json.JSONDecodeError, ValueError, TypeError) as e:
                logger.debug(f"Value is not JSON, returning as string", exception=e, value=str(value)[:50])
                return str(value)

        return str(value)

    def apply_approved_changes_manually(self, batch_size: int = 5000) -> bool:
        """Apply all approved changes that haven't been applied yet.

        Processes changes in batches for better progress visibility and to avoid timeouts.

        Args:
            batch_size: Number of change IDs to process per batch (default 5000)

        Returns:
            True if successful, False otherwise
        """
        try:
            # Get count first for progress display
            count_query = f"""
            SELECT COUNT(*) as cnt
            FROM {self.change_log_table}
            WHERE IS_VALIDATED = TRUE
            AND APPLIED_TO_MAIN = FALSE
            """
            count_result = self.session.sql(count_query).collect()
            total_pending = count_result[0]['CNT'] if count_result else 0

            if total_pending == 0:
                st.info("✅ All approved changes have already been applied")
                return True

            st.info(f"📊 Found **{total_pending:,}** approved changes to apply")

            # Create progress containers
            progress_bar = st.progress(0)
            status_container = st.empty()
            stats_container = st.empty()

            total_applied = 0
            batch_num = 0

            while True:
                batch_num += 1

                # Get next batch of change IDs
                query = f"""
                SELECT CHANGE_ID
                FROM {self.change_log_table}
                WHERE IS_VALIDATED = TRUE
                AND APPLIED_TO_MAIN = FALSE
                ORDER BY CHANGE_TIMESTAMP ASC
                LIMIT {batch_size}
                """

                pending_changes = self.session.sql(query).to_pandas()

                if pending_changes.empty:
                    break

                change_ids = pending_changes['CHANGE_ID'].tolist()
                batch_count = len(change_ids)

                # Update progress display
                status_container.info(f"⚙️ Processing batch {batch_num}: {batch_count:,} changes...")

                # Apply this batch
                self._apply_approved_changes(change_ids)

                total_applied += batch_count

                # Update progress bar
                progress_pct = min(total_applied / total_pending, 1.0)
                progress_bar.progress(progress_pct)

                # Update stats
                remaining = total_pending - total_applied
                stats_container.success(f"✅ Applied: **{total_applied:,}** / {total_pending:,} ({progress_pct*100:.1f}%) | Remaining: **{remaining:,}**")

                # If we got fewer than batch_size, we're done
                if batch_count < batch_size:
                    break

            # Final status
            progress_bar.progress(1.0)
            status_container.empty()
            st.success(f"✅ Successfully applied **{total_applied:,}** changes in {batch_num} batch(es)")

            return True

        except Exception as e:
            st.error(f"Error applying approved changes: {str(e)}")
            logger.error("Error in apply_approved_changes_manually", exception=e)
            return False

    def get_stuck_parent_level_changes(self) -> pd.DataFrame:
        """Get parent-level changes that were marked as applied but data wasn't written to GP IDs

        These are historical changes where:
        - HIERARCHY_LEVEL is a parent level (PL3, PL2, PL1, Product Group)
        - APPLIED_TO_MAIN = TRUE (marked as applied)
        - But the corresponding GP ID records have NULL assessment values OR missing APPROVAL_STATUS

        Returns DataFrame with columns:
        - IDENTIFIER
        - HIERARCHY_MODEL
        - HIERARCHY_LEVEL
        - TOTAL_CHANGES
        - VALIDATED_DATE
        - GP_ID_COUNT (how many GP IDs should have the data)
        - NULL_GP_ID_COUNT (how many GP IDs are missing KPI data)
        - UNAPPROVED_COUNT (how many GP IDs are missing APPROVAL_STATUS='APPROVED')
        """
        try:
            # Find parent-level changes that are marked as applied
            # but where the child GP IDs still have NULL KPI values or missing approval status
            # EXCLUDES manual entries (IDENTIFIER_SOURCE = 'MANUAL_ENTRY') since they have no children
            query = f"""
            WITH parent_changes AS (
                -- Get all parent-level changes marked as applied
                -- Note: Manual entries are typically at GP ID level, not parent levels,
                -- so filtering to parent levels already excludes most manual entries
                SELECT
                    cl.IDENTIFIER,
                    cl.HIERARCHY_MODEL,
                    cl.HIERARCHY_LEVEL,
                    COUNT(*) as TOTAL_CHANGES,
                    MAX(cl.CHANGE_VALIDATION_TIMESTAMP) as VALIDATED_DATE
                FROM {self.change_log_table} cl
                WHERE cl.IS_VALIDATED = TRUE
                  AND cl.APPLIED_TO_MAIN = TRUE
                  AND cl.HIERARCHY_LEVEL IN ('Product Line 3', 'Product Line 2', 'Product Line 1', 'Product Group')
                  AND cl.HIERARCHY_MODEL = 'Product Line (GPID)'
                GROUP BY cl.IDENTIFIER, cl.HIERARCHY_MODEL, cl.HIERARCHY_LEVEL
            ),
            gpid_status AS (
                -- Check GP ID records for each parent identifier
                SELECT
                    pc.IDENTIFIER,
                    pc.HIERARCHY_MODEL,
                    pc.HIERARCHY_LEVEL,
                    pc.TOTAL_CHANGES,
                    pc.VALIDATED_DATE,
                    COUNT(DISTINCT a."GP ID") as GP_ID_COUNT,
                    SUM(CASE WHEN a."KPI1_Design" IS NULL AND a."KPI2_Sourcing" IS NULL
                             AND a."KPI3_Wastetolandfill" IS NULL AND a."KPI4_PackagingandLogistics" IS NULL THEN 1 ELSE 0 END) as NULL_GP_ID_COUNT,
                    SUM(CASE WHEN a.APPROVAL_STATUS IS NULL OR a.APPROVAL_STATUS != 'APPROVED' THEN 1 ELSE 0 END) as UNAPPROVED_COUNT
                FROM parent_changes pc
                LEFT JOIN {self.assessment_table} a
                    ON (
                        (pc.HIERARCHY_LEVEL = 'Product Line 3' AND a."Product Line 3 Code" = pc.IDENTIFIER)
                        OR (pc.HIERARCHY_LEVEL = 'Product Line 2' AND a."Product Line 2 Code" = pc.IDENTIFIER)
                        OR (pc.HIERARCHY_LEVEL = 'Product Line 1' AND a."Product Line 1 Code" = pc.IDENTIFIER)
                        OR (pc.HIERARCHY_LEVEL = 'Product Group' AND a."Product Group" = pc.IDENTIFIER)
                    )
                    AND a.HIERARCHY_MODEL = pc.HIERARCHY_MODEL
                GROUP BY pc.IDENTIFIER, pc.HIERARCHY_MODEL, pc.HIERARCHY_LEVEL, pc.TOTAL_CHANGES, pc.VALIDATED_DATE
            )
            SELECT *
            FROM gpid_status
            WHERE NULL_GP_ID_COUNT > 0 OR GP_ID_COUNT = 0 OR UNAPPROVED_COUNT > 0
            ORDER BY VALIDATED_DATE DESC
            """

            return self.session.sql(query).to_pandas()

        except Exception as e:
            logger.error("Error getting stuck parent-level changes", exception=e)
            st.error(f"Error loading stuck parent-level changes: {str(e)}")
            return pd.DataFrame()

    def reapply_parent_level_changes(self, identifiers: List[dict] = None) -> dict:
        """Re-apply parent-level changes that were marked as applied but data wasn't written

        This method:
        1. Resets APPLIED_TO_MAIN = FALSE for the specified (or all stuck) parent-level changes
        2. Calls _apply_approved_changes() which now has correct UPDATE logic for parent levels

        Args:
            identifiers: Optional list of dicts with keys: IDENTIFIER, HIERARCHY_MODEL, HIERARCHY_LEVEL
                        If None, re-applies ALL stuck parent-level changes

        Returns:
            dict with keys: success (bool), message (str), changes_reapplied (int)
        """
        try:
            if identifiers:
                # Reset specific identifiers
                reset_count = 0
                for id_info in identifiers:
                    reset_query = f"""
                    UPDATE {self.change_log_table}
                    SET APPLIED_TO_MAIN = FALSE
                    WHERE IDENTIFIER = ?
                      AND HIERARCHY_MODEL = ?
                      AND HIERARCHY_LEVEL = ?
                      AND IS_VALIDATED = TRUE
                      AND APPLIED_TO_MAIN = TRUE
                    """
                    self.session.sql(reset_query, [
                        id_info['IDENTIFIER'],
                        id_info['HIERARCHY_MODEL'],
                        id_info['HIERARCHY_LEVEL']
                    ]).collect()

                    # Count how many were reset
                    count_query = f"""
                    SELECT COUNT(*) as cnt
                    FROM {self.change_log_table}
                    WHERE IDENTIFIER = ?
                      AND HIERARCHY_MODEL = ?
                      AND HIERARCHY_LEVEL = ?
                      AND IS_VALIDATED = TRUE
                      AND APPLIED_TO_MAIN = FALSE
                    """
                    count_result = self.session.sql(count_query, [
                        id_info['IDENTIFIER'],
                        id_info['HIERARCHY_MODEL'],
                        id_info['HIERARCHY_LEVEL']
                    ]).collect()
                    reset_count += count_result[0]['CNT'] if count_result else 0

                st.info(f"Reset {reset_count} changes for {len(identifiers)} identifier(s)")
            else:
                # Reset ALL stuck parent-level changes
                reset_query = f"""
                UPDATE {self.change_log_table}
                SET APPLIED_TO_MAIN = FALSE
                WHERE IS_VALIDATED = TRUE
                  AND APPLIED_TO_MAIN = TRUE
                  AND HIERARCHY_LEVEL IN ('Product Line 3', 'Product Line 2', 'Product Line 1', 'Product Group')
                  AND HIERARCHY_MODEL = 'Product Line (GPID)'
                """
                self.session.sql(reset_query).collect()

                # Count how many were reset
                count_query = f"""
                SELECT COUNT(*) as cnt
                FROM {self.change_log_table}
                WHERE IS_VALIDATED = TRUE
                  AND APPLIED_TO_MAIN = FALSE
                  AND HIERARCHY_LEVEL IN ('Product Line 3', 'Product Line 2', 'Product Line 1', 'Product Group')
                  AND HIERARCHY_MODEL = 'Product Line (GPID)'
                """
                count_result = self.session.sql(count_query).collect()
                reset_count = count_result[0]['CNT'] if count_result else 0

                st.info(f"Reset {reset_count} parent-level changes")

            if reset_count == 0:
                return {
                    'success': True,
                    'message': 'No changes to re-apply',
                    'changes_reapplied': 0
                }

            # Now apply the changes using the corrected logic
            # Get all the change IDs that need to be applied
            if identifiers:
                all_change_ids = []
                for id_info in identifiers:
                    query = f"""
                    SELECT CHANGE_ID
                    FROM {self.change_log_table}
                    WHERE IS_VALIDATED = TRUE
                      AND APPLIED_TO_MAIN = FALSE
                      AND IDENTIFIER = ?
                      AND HIERARCHY_MODEL = ?
                      AND HIERARCHY_LEVEL = ?
                    """
                    result = self.session.sql(query, [
                        id_info['IDENTIFIER'],
                        id_info['HIERARCHY_MODEL'],
                        id_info['HIERARCHY_LEVEL']
                    ]).to_pandas()

                    if not result.empty:
                        all_change_ids.extend(result['CHANGE_ID'].tolist())
            else:
                query = f"""
                SELECT CHANGE_ID
                FROM {self.change_log_table}
                WHERE IS_VALIDATED = TRUE
                  AND APPLIED_TO_MAIN = FALSE
                  AND HIERARCHY_LEVEL IN ('Product Line 3', 'Product Line 2', 'Product Line 1', 'Product Group')
                  AND HIERARCHY_MODEL = 'Product Line (GPID)'
                """
                result = self.session.sql(query).to_pandas()
                all_change_ids = result['CHANGE_ID'].tolist() if not result.empty else []

            if all_change_ids:
                st.info(f"Applying {len(all_change_ids)} parent-level changes with corrected logic...")
                self._apply_approved_changes(all_change_ids)

            return {
                'success': True,
                'message': f'Successfully re-applied {len(all_change_ids)} changes',
                'changes_reapplied': len(all_change_ids)
            }

        except Exception as e:
            error_msg = f"Error re-applying parent-level changes: {str(e)}"
            logger.error(error_msg, exception=e)
            st.error(error_msg)
            return {
                'success': False,
                'message': error_msg,
                'changes_reapplied': 0
            }