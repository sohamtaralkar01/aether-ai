# Contributing to AETHER AI

Thank you for your interest in contributing to **AETHER AI**!

## Development Setup

1. **Fork & clone** the repository, then create a feature branch (`feat/...`, `fix/...`, or `chore/...`).
2. **Backend (`apps/api`):**
   - Python `3.12`
   - `cd apps/api && python3 -m venv .venv && source .venv/bin/activate`
   - `pip install -r requirements.txt`
   - `cp .env.example .env` (never commit `.env` or real API keys)
   - `uvicorn app.main:app --reload --port 8000`
3. **Frontend (`apps/web`):**
   - Node.js `22 LTS`
   - `cd apps/web && npm install`
   - `cp .env.local.example .env.local`
   - `npm run dev`

## Before Opening a Pull Request

- Run backend tests: `cd apps/api && .venv/bin/pytest -q`
- Run frontend checks: `cd apps/web && npx tsc --noEmit && npm run build`
- Never commit `.env` files, API keys, passwords, databases (`*.db`), or generated artifacts.
- Keep pull requests focused, honest about limitations, and backed by tests.
- Report security issues privately as described in [SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions will be licensed under the [MIT License](LICENSE).
