# Testing

## Native Windows

```powershell
.\dev.ps1 test
```

Direct pytest:

```powershell
python -m pytest web\backend\tests -v
```

## Coverage

```powershell
python -m pytest web\backend\tests --cov=app --cov-report=term-missing
```

## Existing test areas

The test suite should cover:

- domain models and validation;
- mock and real provider selection;
- metrics repository and SQLite transactions;
- API health/provider mode;
- backup and restore validation;
- exceptions;
- scheduler behavior;
- authentication and action concurrency.

## Current verified result

Windows native run at this stage:

- Backend foundation/API: 8 tests passed.
- Frontend TypeScript typecheck passed.
- Frontend production build passed.
- Frontend dependencies: npm audit reported 0 vulnerabilities.

Arch/Linux systemd tests must be performed on a real Arch user session.
