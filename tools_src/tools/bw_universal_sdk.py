"""Public facade for the shared Blackwing Universal SDK.

Keeps bw_target as the single game-target definition and composes the shared
compatibility and source-preserving batch package APIs.
"""
import bw_target
import bw_compat
import bw_batch_convert
import asset_loading_backends

SDK_VERSION = bw_compat.SDK_VERSION
validate_target = bw_target.validate_target
detect_asset = bw_compat.detect_asset
discover_project = bw_compat.discover_project
audit_registry = bw_compat.audit_registry
selector_registration = bw_compat.selector_registration
convert_project = bw_batch_convert.convert_project

# Shared runtime route discovery is intentionally distinct from conversion:
# a BO3 intermediate package is not a BO7 native runtime package.
list_loading_backends = asset_loading_backends.list_backends
select_loading_backend = asset_loading_backends.select_backend
require_loading_capabilities = asset_loading_backends.require_capabilities
build_kronos_overlay_package = asset_loading_backends.build_kronos_overlay_package
prepare_bo3_project = asset_loading_backends.prepare_bo3_project

