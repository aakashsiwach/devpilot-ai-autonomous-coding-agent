# Contributing

1. Create a feature branch from `main`.
2. Keep changes scoped and add tests for behavior.
3. Run backend checks: `cd backend && ruff check app tests && pytest`.
4. Run frontend checks: `cd frontend && npm install && npm run build`.
5. Never commit secrets, repository contents, private logs or generated artifacts.
6. Document external integrations and their permission requirements.
7. Submit a Pull Request with problem statement, implementation notes, tests and security impact.

For coding-agent changes, include a reproducible fixture and verify that approval gates cannot be bypassed.
