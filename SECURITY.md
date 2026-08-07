# Security policy

## Supported version

Security fixes are applied to the current default branch. TraceDrill has not reached a stable production release.

## Report a vulnerability

Please use GitHub's private vulnerability reporting for this repository. Do not open a public issue for a suspected vulnerability or include credentials, customer data, or exploit details in public discussions.

Include the affected component, reproduction steps, impact, and any suggested mitigation. Reports will be acknowledged after they have been reproduced and scoped.

## Demo boundary

TraceDrill is a local reliability-testing project that uses synthetic data. It is not designed to process production customer information. Keep `.env`, SigNoz service-account keys, local databases, Foundry state, and generated diagnostic data outside version control.
