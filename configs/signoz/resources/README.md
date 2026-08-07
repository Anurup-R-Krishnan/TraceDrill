# Live SigNoz schema snapshots

Do not hand-author dashboard or alert payloads from memory. Run:

```bash
python scripts/signoz-assets.py snapshot
```

The command reads the schema/instruction resources exposed by the **running SigNoz MCP server** and writes timestamped snapshots here. This keeps the repository aligned with the exact MCP and SigNoz versions used for judging.

Generated snapshots are safe to commit after reviewing them. They contain instructions and examples, not API keys.
