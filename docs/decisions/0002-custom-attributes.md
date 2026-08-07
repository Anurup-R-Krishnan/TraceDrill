# ADR 0002: Custom telemetry uses the tracedrill namespace

OpenTelemetry GenAI attributes are used where an applicable convention exists. Product-specific concepts such as run IDs, fault types, replay links, and contract names use `tracedrill.*`. Custom fields are documented and never introduced as if they were official semantic conventions.
