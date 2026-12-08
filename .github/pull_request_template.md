## Summary

## Acceptance criteria

- [ ] AC numbers cited from SPEC §12
- [ ] Tests pass against the simulator / fake ELM
- [ ] Safety tests still green (`tests/safety/`)
- [ ] No new vehicle write except guarded Mode 04

## Demo

```bash
# five-line demo
```

## Checklist

- [ ] `ruff`, `mypy`, `pytest` (coverage ≥ 80)
- [ ] `npm run lint`, `typecheck`, `test`, `build`
- [ ] Playwright smoke if the UI changed
- [ ] Docs updated (`README`, `docs/`, spec tags if a fact was verified)
- [ ] No PDF manuals, VINs, `var/`, or secrets
