"""
Session State Locking Utility
Prevents race conditions during concurrent session state modifications
"""

import streamlit as st
import time
from contextlib import contextmanager
from typing import Optional
from SERVICES.logging_service import logger


class SessionStateLock:
    """Thread-safe locking mechanism for Streamlit session state"""

    MAX_WAIT_TIME = 5.0  # Maximum seconds to wait for lock
    POLL_INTERVAL = 0.1  # Check lock status every 100ms

    @staticmethod
    def _get_lock_key(resource_key: str) -> str:
        """Generate lock key for a resource"""
        return f"_lock_{resource_key}"

    @staticmethod
    def _get_lock_owner_key(resource_key: str) -> str:
        """Generate lock owner key for debugging"""
        return f"_lock_owner_{resource_key}"

    @classmethod
    @contextmanager
    def acquire(cls, resource_key: str, owner: Optional[str] = None, timeout: float = MAX_WAIT_TIME):
        """
        Acquire a lock on a session state resource

        Args:
            resource_key: The session state key to lock
            owner: Optional identifier for debugging (e.g., function name)
            timeout: Maximum time to wait for lock (default: 5 seconds)

        Usage:
            with SessionStateLock.acquire('file_upload_state'):
                st.session_state.file_upload_state = 'processing'
                # ... do work ...

        Raises:
            TimeoutError: If lock cannot be acquired within timeout period
        """
        lock_key = cls._get_lock_key(resource_key)
        owner_key = cls._get_lock_owner_key(resource_key)
        owner_id = owner or "unknown"

        start_time = time.time()
        acquired = False

        try:
            # Try to acquire lock
            while time.time() - start_time < timeout:
                if not st.session_state.get(lock_key, False):
                    # Lock is available
                    st.session_state[lock_key] = True
                    st.session_state[owner_key] = owner_id
                    acquired = True
                    logger.debug(f"Lock acquired for {resource_key} by {owner_id}")
                    break
                else:
                    # Lock is held by someone else
                    current_owner = st.session_state.get(owner_key, "unknown")
                    logger.debug(f"Waiting for lock on {resource_key} (held by {current_owner})")
                    time.sleep(cls.POLL_INTERVAL)

            if not acquired:
                current_owner = st.session_state.get(owner_key, "unknown")
                error_msg = f"Timeout acquiring lock on {resource_key} (held by {current_owner}) after {timeout}s"
                logger.error(error_msg)
                raise TimeoutError(error_msg)

            # Lock acquired, yield control to caller
            yield

        finally:
            # Always release lock when done (even if exception occurred)
            if acquired:
                st.session_state[lock_key] = False
                st.session_state[owner_key] = None
                logger.debug(f"Lock released for {resource_key} by {owner_id}")

    @classmethod
    def is_locked(cls, resource_key: str) -> bool:
        """Check if a resource is currently locked"""
        lock_key = cls._get_lock_key(resource_key)
        return st.session_state.get(lock_key, False)

    @classmethod
    def get_lock_owner(cls, resource_key: str) -> Optional[str]:
        """Get the current owner of a lock (for debugging)"""
        owner_key = cls._get_lock_owner_key(resource_key)
        return st.session_state.get(owner_key)

    @classmethod
    def force_release(cls, resource_key: str):
        """
        Force release a lock (use with caution!)
        Only use this for error recovery or admin operations
        """
        lock_key = cls._get_lock_key(resource_key)
        owner_key = cls._get_lock_owner_key(resource_key)

        if cls.is_locked(resource_key):
            old_owner = cls.get_lock_owner(resource_key)
            st.session_state[lock_key] = False
            st.session_state[owner_key] = None
            logger.warning(f"Force released lock on {resource_key} (was held by {old_owner})")
        else:
            logger.debug(f"Attempted force release of unlocked resource {resource_key}")


# Convenience decorator for functions that need locking
def requires_lock(resource_key: str, timeout: float = 5.0):
    """
    Decorator to automatically acquire lock for a function

    Usage:
        @requires_lock('save_assessment')
        def save_assessment_data(identifier, data):
            # ... safe to modify session state ...
            pass
    """
    def decorator(func):
        def wrapper(*args, **kwargs):
            owner = f"{func.__module__}.{func.__name__}"
            with SessionStateLock.acquire(resource_key, owner=owner, timeout=timeout):
                return func(*args, **kwargs)
        return wrapper
    return decorator


# Example usage patterns:
"""
# Pattern 1: Context manager (recommended)
with SessionStateLock.acquire('file_upload_state', owner='process_excel_upload'):
    st.session_state.file_upload_state = 'processing'
    # ... do work ...
    st.session_state.file_upload_state = 'complete'

# Pattern 2: Decorator (for entire functions)
@requires_lock('save_operation')
def save_multiple_assessments(identifiers, data):
    for identifier in identifiers:
        # ... save logic ...
        pass

# Pattern 3: Manual check (for advisory locking)
if SessionStateLock.is_locked('batch_operation'):
    st.warning("Batch operation in progress, please wait...")
else:
    process_batch()
"""