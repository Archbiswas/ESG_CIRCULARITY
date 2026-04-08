#!/usr/bin/env python3
"""
Debug Data Access Issues
Quick script to check why identifier 31069 has no data available
"""

import streamlit as st
import pandas as pd

def debug_identifier_access():
    """Debug why identifier 31069 shows no data"""

    st.title("🔍 Debug: Why No Data Available for 31069?")

    identifier = "31069"
    hierarchy_level = "Product Group"  # Assuming from screenshot

    st.info(f"**Investigating:** {identifier} at level {hierarchy_level}")

    # 1. Check direct table access (bypassing RLS temporarily)
    st.subheader("1. Direct Table Check")
    try:
        # Check if identifier exists in main table at all
        direct_query = """
        SELECT COUNT(*) as record_count,
               HIERARCHY_MODEL,
               "Product Group",
               "GP ID",
               "Division"
        FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
        WHERE "Product Group" = ?
        GROUP BY HIERARCHY_MODEL, "Product Group", "GP ID", "Division"
        LIMIT 5
        """

        if 'data_service' in st.session_state:
            result = st.session_state.data_service.session.sql(direct_query, [identifier]).to_pandas()

            if result.empty:
                st.error(f"❌ **No records found** for Product Group '{identifier}' in T_CIRCULARITY_ASSESSMENTS")
                st.write("**Possible causes:**")
                st.write("- Identifier doesn't exist in database")
                st.write("- Wrong hierarchy level (should be GP ID, Product Line 1-3?)")
                st.write("- Data hasn't been synced from dimension tables")
            else:
                st.success(f"✅ **Found {len(result)} record(s)** in main table")
                st.dataframe(result)

        else:
            st.error("Data service not available - run this from the app")

    except Exception as e:
        st.error(f"Direct query failed: {str(e)}")

    # 2. Check RLS view access
    st.subheader("2. RLS View Check")
    try:
        if 'data_service' in st.session_state:
            # Try the actual method being used
            data = st.session_state.data_service.get_data(identifier, hierarchy_level)

            if data.empty:
                st.error("❌ **RLS view returns empty** - permission or data issue")

                # Check user's access scope
                scope = st.session_state.data_service.get_allowed_scope()
                st.write("**Your access scope:**")
                if not scope.empty:
                    divisions = sorted(scope['DIVISION'].unique())
                    st.write(f"Divisions: {divisions}")

                    # Check if this identifier's division is in scope
                    st.subheader("3. Division Check")
                    division_query = """
                    SELECT DISTINCT "Division", "Product Group"
                    FROM PERSISTENT_CIRCULARITY.T_CIRCULARITY_ASSESSMENTS
                    WHERE "Product Group" = ?
                    """
                    div_result = st.session_state.data_service.session.sql(division_query, [identifier]).to_pandas()

                    if not div_result.empty:
                        identifier_division = div_result.iloc[0]['Division']
                        st.write(f"**Identifier's division:** {identifier_division}")

                        if identifier_division in divisions:
                            st.success("✅ Division access OK - RLS issue elsewhere")
                        else:
                            st.error(f"❌ **Division access denied** - you don't have access to '{identifier_division}'")
                    else:
                        st.error("❌ Could not determine identifier's division")

                else:
                    st.error("❌ No access scope found - RLS configuration issue")
            else:
                st.success(f"✅ **RLS view works** - returned {len(data)} record(s)")
                st.dataframe(data.head())

    except Exception as e:
        st.error(f"RLS query failed: {str(e)}")

    # 4. Check if it's a hierarchy level issue
    st.subheader("4. Hierarchy Level Check")
    try:
        if 'data_service' in st.session_state:
            # Try different hierarchy levels
            levels_to_try = ["Product Group", "Product Line 1", "Product Line 2", "Product Line 3", "GP ID"]

            st.write("**Testing different hierarchy levels:**")
            for level in levels_to_try:
                try:
                    test_data = st.session_state.data_service.get_data(identifier, level)
                    if not test_data.empty:
                        st.success(f"✅ **Found data** at level: {level} ({len(test_data)} records)")
                    else:
                        st.info(f"ℹ️ No data at level: {level}")
                except Exception as e:
                    st.error(f"❌ Error testing {level}: {str(e)}")

    except Exception as e:
        st.error(f"Hierarchy test failed: {str(e)}")

    # 5. Recommendations
    st.subheader("5. 🔧 Recommended Actions")
    st.write("**Based on the results above:**")
    st.write("1. **If no records in main table:** Run data sync from dimension tables")
    st.write("2. **If division access denied:** Contact admin to grant access to required division")
    st.write("3. **If wrong hierarchy level:** Use correct level from hierarchy test results")
    st.write("4. **If RLS issue:** Check RLS policies and user permissions")

if __name__ == "__main__":
    debug_identifier_access()