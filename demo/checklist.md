# Demo checklist

- [ ] `casting.yaml.lock` created with the current Foundry version and committed.
- [ ] SigNoz UI opens on port 8080.
- [ ] OTLP HTTP accepts telemetry on port 4318.
- [ ] MCP `/livez` succeeds on port 8000.
- [ ] Service-account key is in `.env`, not Git.
- [ ] Healthy baseline passes all six contracts.
- [ ] Timeout v1 fails completion, attempts, and latency.
- [ ] Timeout v3 replay uses one attempt plus cached fallback and zero violations.
- [ ] One dashboard and one alert work before polishing additional assets.
- [ ] MCP report contains a trace query, log query, metric query, and limitations.
- [ ] `make test` and `npm run build` pass.
- [ ] Clean-clone setup has been rehearsed.
- [ ] Screenshots and a backup recording exist.
