"""
Assessment Service
Handles circularity assessment calculations using centralized KPI definitions
"""

import pandas as pd
from typing import Dict, Any
from datetime import datetime
from config import KPI_DEFINITIONS, KPI_CATEGORIES
from SERVICES.logging_service import logger


class AssessmentService:
    """Circularity assessment calculation service using centralized config"""

    def __init__(self):
        """Initialize assessment service with centralized KPI definitions"""
        # Use centralized KPI definitions from config.py
        self.kpi_definitions = KPI_DEFINITIONS
        self.kpi_categories = KPI_CATEGORIES

        # Build backward-compatible kpi_config from centralized definitions
        self.kpi_config = self._build_legacy_config()

    def _build_legacy_config(self) -> Dict[str, Any]:
        """Build legacy kpi_config structure from centralized definitions"""
        legacy_config = {}

        for kpi_id, kpi_def in self.kpi_definitions.items():
            category = kpi_def['category']
            kpi_type = kpi_def['type']

            config = {
                'type': kpi_type,
                'weight': kpi_def.get('weight', 1.0)
            }

            if kpi_type == 'threshold':
                db_fields = kpi_def['database_fields']
                calc = kpi_def['calculation']
                config.update({
                    'primary_field': db_fields['primary'],
                    'threshold_field': db_fields.get('threshold'),
                    'default_threshold': calc.get('default_threshold', 80.0),  # Updated to 80% per Wiki July 2025
                    'exception_threshold': calc.get('exception_threshold', 40.0)  # For EL BA
                })

            elif kpi_type == 'calculated':
                db_fields = kpi_def['database_fields']
                calc = kpi_def['calculation']

                if kpi_id == 'KPI2_Sourcing':
                    config.update({
                        'weight_field': db_fields['weight'],
                        'material_fields': db_fields['materials'],
                        'threshold': calc['threshold']
                    })
                elif kpi_id == 'KPI4_PackagingandLogistics':
                    config.update({
                        'weight_field': db_fields['total_weight'],
                        'percentage_field': db_fields['percentage'],
                        'threshold': calc['threshold']
                    })

            elif kpi_type == 'check':
                db_fields = kpi_def['database_fields']
                calc = kpi_def['calculation']
                config.update({
                    'field': db_fields['primary']
                })

                if 'expected_value' in calc:
                    config['expected_value'] = calc['expected_value']
                elif 'expected_values' in calc:
                    config['expected_values'] = calc['expected_values']

            elif kpi_type == 'multi_check':
                db_fields = kpi_def['database_fields']
                calc = kpi_def['calculation']
                config.update({
                    'field': db_fields['primary'],
                    'secondary_field': db_fields.get('secondary'),
                    'calculation': calc
                })

            elif kpi_type == 'any_check':
                db_fields = kpi_def['database_fields']
                calc = kpi_def['calculation']
                config.update({
                    'field': db_fields['primary'],
                    'calculation': calc
                })

            elif kpi_type == 'category_check':
                db_fields = kpi_def['database_fields']
                calc = kpi_def['calculation']
                config.update({
                    'field': db_fields['primary'],
                    'calculation': calc
                })

            legacy_config[category] = config

        return legacy_config

    def calculate_assessment(self, data: pd.DataFrame,
                           hierarchy_level: str = "GP ID") -> Dict[str, Any]:
        """
        Calculate assessment for any hierarchy level
        Handles both individual and aggregated data
        """
        if data.empty:
            logger.warning(f"Cannot calculate assessment - no data provided for level {hierarchy_level}")
            return {
                'score': 0,
                'kpis_fulfilled': 0,
                'total_kpis': 8,
                'status': 'No Data',
                'category_results': {}
            }

        # Convert to dict
        if isinstance(data, pd.DataFrame):
            record = data.iloc[0].to_dict()
        else:
            record = data

        identifier = record.get('identifier', record.get('GP ID', record.get('CID', 'Unknown')))
        
        # Calculate each KPI category
        category_results = {}
        kpis_fulfilled = 0

        for category, config in self.kpi_config.items():
            result = self._assess_category(category, config, record, hierarchy_level)
            category_results[category] = result

            if result['met']:
                kpis_fulfilled += 1

        # Calculate overall score - simple percentage of KPIs fulfilled
        # Score is always divisible by 12.5% (1/8 = 12.5%)
        total_kpis = len(self.kpi_config)
        overall_score = (kpis_fulfilled / total_kpis * 100) if total_kpis > 0 else 0

        # Note: Confidence factor removed - all hierarchy levels get full score
        
        # Extract KPI values for saving using centralized definitions
        kpi_data = {}

        # Map category results to KPI IDs using centralized mapping
        for kpi_id, kpi_def in self.kpi_definitions.items():
            category = kpi_def['category']
            if category in category_results:
                kpi_data[kpi_id] = 1 if category_results[category]['met'] else 0

        # Add summary fields
        kpi_data.update({
            'KPIs_fulfilled': kpis_fulfilled,
            'KPI_Ratio': kpis_fulfilled / len(self.kpi_definitions)
        })

        # Log assessment completion
        logger.log_assessment_calculation(
            identifier=str(identifier),
            score=overall_score,
            kpis_fulfilled=kpis_fulfilled,
            hierarchy_level=hierarchy_level
        )

        return {
            'score': overall_score,
            'kpis_fulfilled': kpis_fulfilled,
            'total_kpis': len(self.kpi_config),
            'hierarchy_level': hierarchy_level,
            'identifier': record.get('identifier', ''),
            'product_count': record.get('product_count', 1),
            'assessment_date': datetime.now().isoformat(),
            'category_results': category_results,
            'kpi_data': kpi_data,
            'status': self._get_overall_status(overall_score)
        }
    
    def _assess_category(self, name: str, config: Dict,
                        data: Dict, level: str) -> Dict[str, Any]:
        """Assess individual KPI category"""

        if config['type'] == 'threshold':
            return self._assess_threshold(name, config, data)
        elif config['type'] == 'check':
            return self._assess_check(name, config, data, level)
        elif config['type'] == 'multi_check':
            return self._assess_multi_check(name, config, data, level)
        elif config['type'] == 'any_check':
            return self._assess_any_check(name, config, data, level)
        elif config['type'] == 'category_check':
            return self._assess_category_check(name, config, data, level)
        elif config['type'] == 'calculated':
            return self._assess_calculated(name, config, data)
        else:
            return {'score': 0, 'met': False, 'status': 'Unknown Type'}
    
    def _assess_threshold(self, name: str, config: Dict, data: Dict) -> Dict[str, Any]:
        """Assess threshold-based KPI"""
        field = config.get('primary_field')
        value = data.get(field, 0)
        
        # Get threshold
        threshold_field = config.get('threshold_field')
        if threshold_field and threshold_field in data:
            threshold = data[threshold_field]
        else:
            threshold = config.get('default_threshold', 80)  # Updated to 80% per Wiki July 2025
        
        # Handle None values and type conversion - convert each separately for safety
        try:
            if value is None or value == '':
                value = 0.0
            elif isinstance(value, str) and value.strip().upper() == 'NAN':
                # Handle string "NaN" explicitly
                value = 0.0
            else:
                value = float(value)
        except (ValueError, TypeError) as e:
            logger.warning(f"KPI value conversion error: value={value}, type={type(value)}", exception=e)
            value = 0.0

        try:
            if threshold is None or threshold == '':
                threshold = 80.0  # Updated to 80% per Wiki
            elif isinstance(threshold, str) and threshold.strip().upper() == 'NAN':
                # Handle string "NaN" explicitly
                threshold = 80.0  # Updated to 80% per Wiki
            else:
                threshold = float(threshold)
        except (ValueError, TypeError) as e:
            logger.warning(f"KPI threshold conversion error: threshold={threshold}, type={type(threshold)}", exception=e)
            threshold = 80.0  # Updated to 80% per Wiki

        # Ensure both are numeric (final safety check)
        if not isinstance(value, (int, float)):
            logger.error(f"KPI value is not numeric after conversion: {value} (type: {type(value)})")
            value = 0.0
        if not isinstance(threshold, (int, float)):
            logger.error(f"KPI threshold is not numeric after conversion: {threshold} (type: {type(threshold)})")
            threshold = 80.0

        # Calculate score - binary (100 if met, 0 if not met)
        # KPIs are either met or not met - no partial scores
        if value >= threshold:
            score = 100
            met = True
            status = 'Met'
        else:
            score = 0
            met = False
            status = 'Not Met'

        return {
            'score': score,
            'met': met,
            'value': value,
            'threshold': threshold,
            'status': status
        }
    
    def _check_8year_compliance(self, data: Dict) -> bool:
        """
        Check if mandatory 8-year requirements are met (NEW MAY 2025)
        At least one of the following must be "Yes":
        - Product_Durability_2: Spare parts for 8 years
        - Product_Durability_5: Hardware/software support for 8 years
        """
        mandatory_8year_fields = [
            'Product_Durability_2',  # Spare parts for 8 years
            'Product_Durability_5',  # Hardware/software support for 8 years
        ]

        for mandatory_field in mandatory_8year_fields:
            field_value = data.get(mandatory_field)
            if field_value in ['Y', 'Yes', True, 'yes', 'y']:
                return True
        return False

    def _assess_check(self, name: str, config: Dict,
                     data: Dict, level: str) -> Dict[str, Any]:
        """Assess checkbox/boolean KPI"""
        field = config.get('field')
        value = data.get(field)

        # Debug for Waste to Landfill KPI
        if name == "Waste to Landfill":
            import streamlit as st
            from config import is_current_user_admin
            is_admin = is_current_user_admin()
            if is_admin:
                st.write(f"🔧 [ADMIN ONLY] 🔍 KPI3 Debug - Field: {field}, Value received: '{value}', Type: {type(value).__name__}")

        # For aggregated data (at non-leaf hierarchy levels)
        # Check if this is a leaf level (deepest level in hierarchy)
        from config import GPID_HIERARCHY_LEVELS, CID_HIERARCHY_LEVELS
        gpid_levels = list(GPID_HIERARCHY_LEVELS.keys())
        cid_levels = CID_HIERARCHY_LEVELS

        is_leaf_level = (level == gpid_levels[-1] or level == cid_levels[-1])  # GP ID or CID Level 8

        if not is_leaf_level and field + '_pct' in data:
            # Use aggregated percentage data for non-leaf levels
            pct_value = data[field + '_pct']
            score = float(pct_value) if pct_value else 0
            met = score >= 50  # Majority rule
        else:
            # Direct check
            expected = config.get('expected_values', config.get('expected_value'))
            if isinstance(expected, list):
                met = value in expected
            else:
                met = value == expected

            # Debug for Waste to Landfill KPI
            if name == "Waste to Landfill":
                import streamlit as st
                from config import is_current_user_admin
                is_admin = is_current_user_admin()
                if is_admin:
                    st.write(f"🔧 [ADMIN ONLY] 🔍 KPI3 Debug - Expected values: {expected}")
                    st.write(f"🔧 [ADMIN ONLY] 🔍 KPI3 Debug - Is value in expected? {met}")
                    st.write(f"🔧 [ADMIN ONLY] 🔍 KPI3 Debug - Comparison: '{value}' in {expected} = {met}")

            # NEW MAY 2025 MANDATORY REQUIREMENT: 8-year spare parts/software availability for KPI6 (Lifetime)
            if name == "Lifetime" and met:
                # Check if product is passive (NEW MAY 2025)
                product_type = data.get('Product_Type', 'Active')  # Default to Active if not specified

                if product_type == 'Passive':
                    # Passive products can use "Design for long lifetime" acceptance criteria
                    # Check if KPI1 Design for long lifetime was met
                    design_lifetime = data.get('Circular Design Principles Lifetime')
                    if design_lifetime in ['Y', 'Yes', True, 'yes', 'y']:
                        has_8year_compliance = True
                    else:
                        # Still check mandatory 8-year fields if design lifetime not met
                        has_8year_compliance = self._check_8year_compliance(data)
                else:
                    # Active products: Check mandatory 8-year requirements
                    has_8year_compliance = self._check_8year_compliance(data)

                # If no 8-year compliance, KPI6 fails (per Wiki May 2025 update)
                if not has_8year_compliance:
                    met = False
                    score = 0
                else:
                    score = 100 if met else 0
            else:
                score = 100 if met else 0

        return {
            'score': score,
            'met': met,
            'value': value,
            'status': 'Met' if met else 'Not Met'
        }

    def _assess_multi_check(self, name: str, config: Dict,
                           data: Dict, level: str) -> Dict[str, Any]:
        """Assess multi-field check KPI (e.g., Recycling requires both Y/N and Doc ID)"""

        # Get required fields configuration
        required_fields = config.get('calculation', {}).get('required_fields', {})

        all_met = True
        status_messages = []

        for field_name, requirement in required_fields.items():
            field_value = data.get(field_name)

            if requirement == "not_empty":
                # Check if field has a non-empty value
                is_met = field_value is not None and str(field_value).strip() not in ['', 'None', 'nan']
                if not is_met:
                    all_met = False
                    status_messages.append(f"{field_name} is empty")
            elif isinstance(requirement, list):
                # Check if value is in expected list
                # Explicitly exclude "Not Set", None, and empty values
                if field_value in [None, '', 'Not Set', 'nan', 'None']:
                    is_met = False
                else:
                    is_met = field_value in requirement
                if not is_met:
                    all_met = False
                    status_messages.append(f"{field_name} must be one of {requirement}")
            else:
                # Direct value comparison
                is_met = field_value == requirement
                if not is_met:
                    all_met = False
                    status_messages.append(f"{field_name} must be {requirement}")

        status = "Met" if all_met else "; ".join(status_messages)
        score = 100 if all_met else 0

        return {
            'score': score,
            'met': all_met,
            'value': f"{len([f for f in required_fields if data.get(f)])}/{len(required_fields)} fields",
            'status': status
        }

    def _assess_any_check(self, name: str, config: Dict,
                         data: Dict, level: str) -> Dict[str, Any]:
        """Assess any-check KPI (e.g., Takeback requires at least one of several options)"""

        # Get fields to check
        fields = config.get('calculation', {}).get('fields', [])
        expected_values = config.get('calculation', {}).get('expected_values', ['Y', 'Yes', True])

        # Check if at least one field has an expected value
        fields_with_yes = []
        for field_name in fields:
            field_value = data.get(field_name)
            if field_value in expected_values:
                fields_with_yes.append(field_name)

        at_least_one = len(fields_with_yes) > 0
        score = 100 if at_least_one else 0

        if at_least_one:
            status = f"Met ({len(fields_with_yes)}/{len(fields)} options offered)"
        else:
            status = "Not Met (no options offered)"

        return {
            'score': score,
            'met': at_least_one,
            'value': f"{len(fields_with_yes)}/{len(fields)} options",
            'status': status
        }

    def _assess_category_check(self, name: str, config: Dict,
                               data: Dict, level: str) -> Dict[str, Any]:
        """Assess category-based KPI (e.g., Lifetime requires at least 1 of 3 categories fulfilled)"""

        # Get categories configuration
        categories = config.get('calculation', {}).get('categories', {})

        categories_fulfilled = []
        categories_status = []

        for category_name, category_config in categories.items():
            fields = category_config.get('fields', [])
            requirement = category_config.get('requirement', 'at_least_one_yes')

            # Check if at least one field in this category has "Y" or "Yes"
            has_yes = False
            yes_count = 0
            for field_name in fields:
                field_value = data.get(field_name)
                if field_value in ['Y', 'Yes', True, 'yes', 'y']:
                    has_yes = True
                    yes_count += 1

            if requirement == 'at_least_one_yes' and has_yes:
                categories_fulfilled.append(category_name)
                categories_status.append(f"✓ {category_name} ({yes_count}/{len(fields)} fields)")
            else:
                categories_status.append(f"✗ {category_name} ({yes_count}/{len(fields)} fields)")

        # KPI6 passes if at least one category is fulfilled
        at_least_one_fulfilled = len(categories_fulfilled) > 0
        score = 100 if at_least_one_fulfilled else 0

        status = f"Met ({len(categories_fulfilled)}/3 categories)" if at_least_one_fulfilled else "Not Met (0/3 categories)"

        return {
            'score': score,
            'met': at_least_one_fulfilled,
            'value': f"{len(categories_fulfilled)}/3 categories fulfilled",
            'status': status,
            'details': '; '.join(categories_status)
        }

    def _assess_calculated(self, name: str, config: Dict, data: Dict) -> Dict[str, Any]:
        """Assess calculated KPI"""
        
        # Special handling for Packaging
        if name == "Packaging & Logistics":
            # Get percentage directly from data (already calculated in Excel)
            percentage = data.get('Packaging_Sustainable_Percentage', 0)

            threshold = config.get('threshold', 65)

            # Score calculation: binary (100 if met, 0 if not met)
            # KPIs are either met or not met - no partial scores
            if percentage >= threshold:
                score = 100
            else:
                score = 0

            return {
                'score': score,
                'met': percentage >= threshold,
                'value': percentage,
                'threshold': threshold,
                'status': f'{percentage:.1f}% sustainable'
            }
        
        # Sourcing materials
        weight_field = config.get('weight_field', 'Product_Total_Weight')
        weight = data.get(weight_field, 0)

        logger.debug(f"KPI2_Sourcing calculation: weight_field={weight_field}, weight={weight}, data_keys={list(data.keys())}")

        # Handle string "NaN" for weight
        try:
            if weight is None or weight == '' or (isinstance(weight, str) and weight.strip().upper() == 'NAN'):
                weight = 0
            else:
                weight = float(weight)
        except (ValueError, TypeError) as e:
            logger.warning(f"KPI2_Sourcing: Weight conversion error: {weight}", exception=e)
            weight = 0

        if not weight or weight == 0:
            logger.warning(f"KPI2_Sourcing: No weight data (weight={weight}, weight_field={weight_field})")
            return {'score': 0, 'met': False, 'status': 'No weight data'}

        total_sustainable = 0
        material_fields = config.get('material_fields', [])
        logger.debug(f"KPI2_Sourcing: Checking {len(material_fields)} material fields")

        for field in material_fields:
            value = data.get(field, 0)
            logger.debug(f"KPI2_Sourcing: {field} = {value} (type: {type(value)})")
            try:
                # Handle None, empty string, string "NaN", and NaN values explicitly
                if value is None or value == '':
                    float_value = 0
                elif isinstance(value, str) and value.strip().upper() == 'NAN':
                    # Handle string "NaN" explicitly
                    logger.debug(f"KPI2_Sourcing: {field} is string 'NaN', treating as 0")
                    float_value = 0
                else:
                    float_value = float(value)
                    # Check if the result is NaN after conversion
                    if pd.isna(float_value):
                        logger.debug(f"KPI2_Sourcing: {field} is NaN, treating as 0")
                        float_value = 0

                total_sustainable += float_value
                logger.debug(f"KPI2_Sourcing: Added {float_value} to total (now {total_sustainable})")
            except (ValueError, TypeError) as e:
                logger.warning(f"Invalid sustainable material value for {field}: {value}", exception=e)
                # Skip invalid values rather than failing entire calculation
                continue

        percentage = (total_sustainable / weight * 100) if weight > 0 else 0

        # Ensure percentage is not NaN (can happen if total_sustainable is NaN)
        if pd.isna(percentage):
            logger.warning(f"KPI2_Sourcing: Percentage is NaN (weight={weight}, total_sustainable={total_sustainable}), defaulting to 0")
            percentage = 0

        threshold = config.get('threshold', 25)

        logger.info(f"KPI2_Sourcing calculation result: weight={weight}, total_sustainable={total_sustainable}, percentage={percentage:.2f}%, threshold={threshold}, met={percentage >= threshold}")

        # Score calculation - binary (100 if met, 0 if not met)
        # KPIs are either met or not met - no partial scores
        if percentage >= threshold:
            score = 100
            met = True
        else:
            score = 0
            met = False

        return {
            'score': score,
            'met': met,
            'value': percentage,
            'threshold': threshold,
            'status': f'{percentage:.1f}% sustainable'
        }
    
    def _get_overall_status(self, score: float) -> str:
        """Get status label based on score"""
        if score >= 80:
            return "Excellent"
        elif score >= 60:
            return "Good"
        elif score >= 40:
            return "Fair"
        else:
            return "Needs Improvement"
        
    def persist_assessment_results(self, identifier: str, hierarchy_level: str, 
                              hierarchy_model: str, assessment_results: Dict,
                              inherit_to_children: bool = False,
                              data_service=None) -> bool:
        """
        Service method: Persist assessment results to database
        Business logic for saving assessments
        """
        if not assessment_results:
            return False

        # Extract KPI data
        kpi_data = assessment_results.get('kpi_data', {})

        # Clean and validate data for saving (proper type conversion)
        from TABS.data_input_tab import clean_kpi_data_for_save
        cleaned_kpi_data = clean_kpi_data_for_save(kpi_data)

        # Add metadata
        cleaned_kpi_data['ASSESSMENT_STATUS'] = 'Direct'
        cleaned_kpi_data['ASSESSMENT_HIERARCHY_LEVEL'] = hierarchy_level

        # Use injected data_service or get from session
        if not data_service:
            from streamlit import session_state
            data_service = session_state.get('data_service')

        if data_service:
            # Check if identifier is from manual entry (session state tracking)
            from streamlit import session_state
            identifier_source = 'VERIFIED'  # Default to verified
            unverified_identifiers = []

            # Check session state for manual entry indicators
            if hierarchy_model == "Offering Tree (CID)":
                # Check CID-specific session state
                session_identifier_source = session_state.get('cid_identifier_source', 'VERIFIED')
                if session_identifier_source == 'MANUAL_ENTRY':
                    identifier_source = 'MANUAL_ENTRY'
                    unverified_identifiers = [identifier]
            else:
                # Check GPID-specific session state (for future use)
                session_identifier_source = session_state.get('gpid_identifier_source', 'VERIFIED')
                if session_identifier_source == 'MANUAL_ENTRY':
                    identifier_source = 'MANUAL_ENTRY'
                    unverified_identifiers = [identifier]

            return data_service.save_assessment_data(
                [identifier],
                hierarchy_model,
                hierarchy_level,
                cleaned_kpi_data,  # Use cleaned data
                inherit_to_children=inherit_to_children,
                unverified_identifiers=unverified_identifiers,
                identifier_source=identifier_source
            )

        return False
    
    def export_results(self, results: Dict[str, Any]) -> pd.DataFrame:
        """Export assessment results to DataFrame"""
        rows = []
        
        # Overall summary
        rows.append({
            'Category': 'OVERALL',
            'Score': results['score'],
            'Status': results['status'],
            'KPIs Met': f"{results['kpis_fulfilled']}/{results['total_kpis']}"
        })
        
        # Category details
        for category, details in results.get('category_results', {}).items():
            rows.append({
                'Category': category,
                'Score': details['score'],
                'Status': details['status'],
                'Value': details.get('value', 'N/A')
            })
        
        return pd.DataFrame(rows)
    
