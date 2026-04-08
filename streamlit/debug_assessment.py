#!/usr/bin/env python3
"""
Debug Assessment Calculation Tool
Helps identify why circularity score is 100% when it shouldn't be
"""

import streamlit as st
import pandas as pd
from SERVICES.assessment_service import AssessmentService
from config import KPI_DEFINITIONS

def debug_assessment_data():
    """Debug assessment calculation step by step"""

    st.title("🔍 Assessment Calculation Debug Tool")
    st.markdown("This tool helps identify why you're getting 100% circularity score")

    # Get current identifier from session
    hierarchy_model = st.session_state.get('hierarchy_model', 'Product Line (GPID)')

    if hierarchy_model == "Offering Tree (CID)":
        identifier = st.session_state.get('current_cid', '')
        hierarchy_level = "CID"
    else:
        identifier = st.session_state.get('current_identifier', '')
        hierarchy_level = st.session_state.get('current_hierarchy', 'GP ID')

    if not identifier:
        st.warning("Please select an identifier in the sidebar first")
        return

    st.info(f"**Debugging Assessment for:** {identifier} ({hierarchy_level})")

    # Get the data
    try:
        data = st.session_state.data_service.get_data(identifier, hierarchy_level, hierarchy_model)

        if data.empty:
            st.error("No data found for this identifier")
            return

        # Convert to dict for analysis
        record = data.iloc[0].to_dict()

        # Initialize assessment service
        assessment_service = AssessmentService()

        st.markdown("---")
        st.subheader("📊 Raw Data Analysis")

        # Show KPI-related fields only
        kpi_fields = {}
        for kpi_id, kpi_def in KPI_DEFINITIONS.items():
            st.markdown(f"**{kpi_id}: {kpi_def['name']}**")

            if kpi_def['type'] == 'threshold':
                primary_field = kpi_def['database_fields']['primary']
                threshold_field = kpi_def['database_fields'].get('threshold')

                primary_value = record.get(primary_field)
                threshold_value = record.get(threshold_field) if threshold_field else kpi_def['calculation']['default_threshold']

                col1, col2 = st.columns(2)
                with col1:
                    st.write(f"Value: `{primary_value}` ({primary_field})")
                with col2:
                    st.write(f"Threshold: `{threshold_value}` ({threshold_field or 'default'})")

                # Show calculation
                try:
                    val = float(primary_value) if primary_value is not None else 0
                    thresh = float(threshold_value) if threshold_value is not None else 75
                    score = min(100, (val / thresh) * 100) if thresh > 0 else (100 if val > 0 else 0)
                    met = score >= 100
                    st.write(f"**Calculation:** {val} / {thresh} * 100 = {score:.1f}% → {'✅ MET' if met else '❌ NOT MET'}")
                except Exception as e:
                    st.error(f"Calculation error: {e}")

            elif kpi_def['type'] == 'check':
                field = kpi_def['database_fields']['primary']
                value = record.get(field)
                expected = kpi_def['calculation'].get('expected_values', kpi_def['calculation'].get('expected_value'))

                st.write(f"Value: `{value}` ({field})")
                st.write(f"Expected: `{expected}`")

                if isinstance(expected, list):
                    met = value in expected
                else:
                    met = value == expected

                st.write(f"**Result:** {'✅ MET' if met else '❌ NOT MET'}")

            elif kpi_def['type'] == 'calculated':
                if kpi_id == 'KPI2_Sourcing':
                    weight = record.get('Product_Total_Weight', 0)
                    materials = kpi_def['database_fields']['materials']

                    st.write(f"Total Weight: `{weight}`")
                    st.write("Sustainable Materials:")

                    total_sustainable = 0
                    for material_field in materials:
                        mat_value = record.get(material_field, 0)
                        st.write(f"  - {material_field}: `{mat_value}`")
                        try:
                            total_sustainable += float(mat_value) if mat_value else 0
                        except:
                            pass

                    try:
                        weight_val = float(weight) if weight else 0
                        if weight_val > 0:
                            percentage = (total_sustainable / weight_val) * 100
                            threshold = kpi_def['calculation']['threshold']
                            score = min(100, (percentage / threshold) * 100) if threshold > 0 else 0
                            met = percentage >= threshold

                            st.write(f"**Calculation:** {total_sustainable} / {weight_val} * 100 = {percentage:.1f}%")
                            st.write(f"**Score:** {percentage:.1f}% / {threshold}% * 100 = {score:.1f}% → {'✅ MET' if met else '❌ NOT MET'}")
                        else:
                            st.write("**No weight data** → ❌ NOT MET")
                    except Exception as e:
                        st.error(f"Calculation error: {e}")

                elif kpi_id == 'KPI4_PackagingandLogistics':
                    total_weight = record.get('Packaging_Total_Weight', 0)
                    sustainable_weight = record.get('Packaging_Sustainable_Weight', 0)
                    percentage_direct = record.get('Packaging_Sustainable_Percentage', 0)

                    st.write(f"Total Weight: `{total_weight}`")
                    st.write(f"Sustainable Weight: `{sustainable_weight}`")
                    st.write(f"Direct Percentage: `{percentage_direct}`")

                    try:
                        if not total_weight or total_weight == 0:
                            percentage = float(percentage_direct) if percentage_direct else 0
                        else:
                            total_val = float(total_weight)
                            sust_val = float(sustainable_weight) if sustainable_weight else 0
                            percentage = (sust_val / total_val * 100) if total_val > 0 else 0

                        threshold = kpi_def['calculation']['threshold']
                        score = min(100, (percentage / threshold) * 100) if threshold > 0 else 0
                        met = percentage >= threshold

                        st.write(f"**Final Percentage:** {percentage:.1f}%")
                        st.write(f"**Score:** {percentage:.1f}% / {threshold}% * 100 = {score:.1f}% → {'✅ MET' if met else '❌ NOT MET'}")
                    except Exception as e:
                        st.error(f"Calculation error: {e}")

            st.markdown("---")

        # Run actual assessment
        st.subheader("🎯 Assessment Results")
        results = assessment_service.calculate_assessment(data, hierarchy_level)

        st.write(f"**Overall Score:** {results['score']:.1f}%")
        st.write(f"**KPIs Fulfilled:** {results['kpis_fulfilled']}/{results['total_kpis']}")
        st.write(f"**Status:** {results['status']}")

        # Show category breakdown
        st.subheader("📋 Category Breakdown")
        for category, details in results.get('category_results', {}).items():
            col1, col2, col3 = st.columns(3)
            with col1:
                st.write(f"**{category}**")
            with col2:
                st.write(f"{details['score']:.1f}%")
            with col3:
                st.write("✅" if details['met'] else "❌")

    except Exception as e:
        st.error(f"Error loading data: {str(e)}")
        st.write("Make sure you have uploaded assessment data and selected an identifier.")

if __name__ == "__main__":
    debug_assessment_data()