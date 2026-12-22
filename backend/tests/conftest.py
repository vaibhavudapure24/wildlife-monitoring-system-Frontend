"""
Pytest configuration and isolated test-only environment fixtures.
"""

import os
import sys

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

# Test-only defaults (not shipped in runtime code)
os.environ.setdefault("API_SECRET_KEY", "pytest_only_api_key")
os.environ.setdefault("JWT_SECRET_KEY", "pytest_only_jwt_secret")
os.environ.setdefault("ADMIN_DEFAULT_PASSWORD", "pytest_admin_pw")
os.environ.setdefault("VIEWER_DEFAULT_PASSWORD", "pytest_viewer_pw")
os.environ.setdefault("DISABLE_CAMERA_AUTOSTART", "true")
