# Device sepolicy for Sunelan Q968 recovery

TWRP recovery built from the minimal manifest runs with a permissive recovery
policy supplied by `system/sepolicy` (recovery). No additional vendor policy
rules are required for the first offline build; device-specific rules can be
added here later if a service is denied at runtime.
