"""
Cache Management Service

Provides selective cache invalidation instead of global cache clearing.
Tracks cached functions and provides targeted invalidation strategies.

Usage:
    from SERVICES.cache_manager import CacheManager

    # Clear specific cached function
    CacheManager.clear_data_cache(identifier="GPID_12345")

    # Clear hierarchy options cache
    CacheManager.clear_hierarchy_cache()

    # Clear all caches (use sparingly)
    CacheManager.clear_all()
"""

import streamlit as st
from typing import Optional, List
from SERVICES.logging_service import logger


class CacheManager:
    """Centralized cache management with selective invalidation"""

    # Track which caches exist
    CACHE_REGISTRY = {
        'data': [],           # Assessment data caches
        'hierarchy': [],      # Hierarchy options caches
        'rls': [],           # RLS permission caches
        'validation': []      # Validation-related caches
    }

    @classmethod
    def register_cache(cls, cache_type: str, cache_key: str):
        """Register a cache for tracking"""
        if cache_type in cls.CACHE_REGISTRY:
            if cache_key not in cls.CACHE_REGISTRY[cache_type]:
                cls.CACHE_REGISTRY[cache_type].append(cache_key)

    @classmethod
    def clear_data_cache(cls, identifier: Optional[str] = None):
        """
        Clear assessment data caches

        Args:
            identifier: Specific identifier to clear (if None, clears all data caches)
        """
        if identifier:
            logger.info(f"Clearing data cache for identifier: {identifier}")
            # Streamlit doesn't support per-key cache clearing yet, so we track affected keys
            # and could implement a version-based cache invalidation pattern
            cls._invalidate_cache_key('data', identifier)
        else:
            logger.info("Clearing all data caches")
            cls._clear_cache_category('data')

    @classmethod
    def clear_hierarchy_cache(cls):
        """Clear hierarchy options caches (called after hierarchy changes)"""
        logger.info("Clearing hierarchy caches")
        cls._clear_cache_category('hierarchy')

    @classmethod
    def clear_rls_cache(cls):
        """Clear RLS permission caches (called after user permissions change)"""
        logger.info("Clearing RLS caches")
        cls._clear_cache_category('rls')

    @classmethod
    def clear_validation_cache(cls):
        """Clear validation-related caches"""
        logger.info("Clearing validation caches")
        cls._clear_cache_category('validation')

    @classmethod
    def clear_all(cls):
        """
        Clear all caches - use sparingly!

        This is the nuclear option and should only be used when necessary.
        Prefer targeted cache clearing methods.
        """
        logger.warning("Clearing ALL caches (global clear)")
        st.cache_data.clear()
        # Reset registry
        for category in cls.CACHE_REGISTRY:
            cls.CACHE_REGISTRY[category] = []

    @classmethod
    def _clear_cache_category(cls, category: str):
        """Clear all caches in a category"""
        if category in cls.CACHE_REGISTRY:
            # For now, Streamlit only supports global cache clearing
            # But we track categories for future selective clearing when Streamlit supports it
            logger.debug(f"Would clear {len(cls.CACHE_REGISTRY[category])} caches in category: {category}")

            # Workaround: Use session state versioning to invalidate caches
            version_key = f"_cache_version_{category}"
            current_version = st.session_state.get(version_key, 0)
            st.session_state[version_key] = current_version + 1
            logger.debug(f"Incremented cache version for {category} to {current_version + 1}")

    @classmethod
    def _invalidate_cache_key(cls, category: str, key: str):
        """Invalidate a specific cache key"""
        version_key = f"_cache_version_{category}_{key}"
        current_version = st.session_state.get(version_key, 0)
        st.session_state[version_key] = current_version + 1
        logger.debug(f"Incremented cache version for {category}:{key} to {current_version + 1}")

    @classmethod
    def get_cache_version(cls, category: str, key: Optional[str] = None) -> int:
        """
        Get current cache version for a category or specific key

        This can be used as a parameter to cached functions to force re-execution
        when the version changes.
        """
        if key:
            version_key = f"_cache_version_{category}_{key}"
        else:
            version_key = f"_cache_version_{category}"
        return st.session_state.get(version_key, 0)


class RerunManager:
    """
    Manages reruns using session state flags instead of immediate st.rerun()

    This reduces the number of reruns by batching state changes and only
    triggering a rerun when necessary.

    Usage:
        # Instead of:
        st.session_state.some_flag = True
        st.rerun()

        # Use:
        RerunManager.schedule_rerun('some_flag', True)

        # At the end of your function/tab:
        RerunManager.execute_if_needed()
    """

    RERUN_FLAG = '_needs_rerun'
    PENDING_CHANGES = '_pending_state_changes'

    @classmethod
    def schedule_rerun(cls, key: Optional[str] = None, value: Optional[any] = None, reason: str = ""):
        """
        Schedule a rerun with optional state change

        Args:
            key: Session state key to update (optional)
            value: Value to set (optional)
            reason: Reason for rerun (for debugging)
        """
        # Mark that we need a rerun
        st.session_state[cls.RERUN_FLAG] = True

        # Store pending state changes
        if key is not None:
            if cls.PENDING_CHANGES not in st.session_state:
                st.session_state[cls.PENDING_CHANGES] = {}
            st.session_state[cls.PENDING_CHANGES][key] = value
            logger.debug(f"Scheduled rerun with state change: {key}={value}, reason: {reason}")
        else:
            logger.debug(f"Scheduled rerun, reason: {reason}")

    @classmethod
    def execute_if_needed(cls):
        """
        Execute scheduled rerun if needed

        Call this at the end of your function/tab to apply all pending changes
        and trigger a single rerun.
        """
        if st.session_state.get(cls.RERUN_FLAG, False):
            # Apply pending state changes
            if cls.PENDING_CHANGES in st.session_state:
                pending = st.session_state[cls.PENDING_CHANGES]
                for key, value in pending.items():
                    st.session_state[key] = value
                    logger.debug(f"Applied pending state change: {key}={value}")
                # Clear pending changes
                del st.session_state[cls.PENDING_CHANGES]

            # Clear the rerun flag
            st.session_state[cls.RERUN_FLAG] = False

            # Execute the rerun
            logger.debug("Executing scheduled rerun")
            st.rerun()

    @classmethod
    def is_scheduled(cls) -> bool:
        """Check if a rerun is scheduled"""
        return st.session_state.get(cls.RERUN_FLAG, False)

    @classmethod
    def cancel(cls):
        """Cancel scheduled rerun"""
        st.session_state[cls.RERUN_FLAG] = False
        if cls.PENDING_CHANGES in st.session_state:
            del st.session_state[cls.PENDING_CHANGES]
        logger.debug("Cancelled scheduled rerun")


class StateManager:
    """
    Helper for managing session state with automatic dirty tracking

    This helps reduce unnecessary reruns by only triggering them when
    state actually changes.

    Usage:
        # Instead of:
        st.session_state.counter = 5
        st.rerun()

        # Use:
        if StateManager.set_if_changed('counter', 5):
            RerunManager.schedule_rerun(reason="Counter changed")
    """

    @classmethod
    def set_if_changed(cls, key: str, value: any) -> bool:
        """
        Set session state value only if it changed

        Returns:
            True if value changed, False if it was the same
        """
        current = st.session_state.get(key)
        if current != value:
            st.session_state[key] = value
            logger.debug(f"State changed: {key}={value} (was {current})")
            return True
        return False

    @classmethod
    def set_multiple_if_changed(cls, updates: dict) -> bool:
        """
        Set multiple session state values only if they changed

        Returns:
            True if any value changed
        """
        any_changed = False
        for key, value in updates.items():
            if cls.set_if_changed(key, value):
                any_changed = True
        return any_changed

    @classmethod
    def toggle(cls, key: str, default: bool = False) -> bool:
        """
        Toggle a boolean session state value

        Returns:
            New value after toggle
        """
        current = st.session_state.get(key, default)
        new_value = not current
        st.session_state[key] = new_value
        logger.debug(f"Toggled state: {key}={new_value} (was {current})")
        return new_value