# ADR 0001: Deterministic provider is the default

The core demo uses a scripted provider instead of a live LLM. This guarantees repeatability, works offline, avoids API cost, and prevents probabilistic model behavior from hiding the reliability story. A real provider can be added behind the same interface after the complete SigNoz workflow is stable.
