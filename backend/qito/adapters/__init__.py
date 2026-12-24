"""Optional application integration hooks. Absent hooks never break QITO."""
from .base import ApplicationAdapter, get_adapter, register_adapter
from .hooks import (
    application_scope,
    current_app,
    get_compactor,
    get_live_bus,
    get_override,
    is_app_overflow,
    limits_override,
    resolve_limits,
    resolve_price,
    resolve_profile,
    set_compactor,
    set_limits_resolver,
    set_live_bus_provider,
    set_overflow_detector,
    set_price_resolver,
    set_profile_resolver,
)

__all__ = ["ApplicationAdapter", "get_adapter", "register_adapter", "application_scope",
           "current_app", "get_compactor", "get_live_bus", "get_override", "is_app_overflow",
           "limits_override", "resolve_limits", "resolve_price", "resolve_profile",
           "set_compactor", "set_limits_resolver", "set_live_bus_provider",
           "set_overflow_detector", "set_price_resolver", "set_profile_resolver"]
