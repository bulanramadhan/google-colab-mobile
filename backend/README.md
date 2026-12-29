# Shared Python core

This directory contains the platform-neutral Python package named colab_manager.

## Contract

- Import root: colab_manager
- Python: 3.10 or newer
- Runtime dependencies: Python standard library only
- Build metadata: repository-root pyproject.toml
- Tests: repository-root tests/, using the standard-library unittest runner after installing the local package with `python -m pip install -e .`

The core defines data contracts, typed errors, and service protocols. Android,
Desktop, CLI, Web API hosts, Colab workers, and MCP adapters must call the same
service implementations rather than duplicate business rules.

The API defaults to disabled and loopback-only. Setting allow_remote_api is an explicit configuration opt-in, not proof that remote exposure is safe; any remote API host must independently enforce SEC-03 authorization, SEC-06 request/origin protections, and SEC-07 authenticated TLS transport.

The initial persistence adapter uses Python's standard-library sqlite3 and versioned migrations. Local file operations use a shared StorageProvider contract and bounded, root-confined filesystem adapter; remote Drive and platform-specific providers are separate adapters. It stores non-secret account metadata, project metadata, and execution summaries only; provider tokens and credentials are deliberately absent.

This package is intentionally not an API server. FastAPI hosting, dependency
injection, persistence, authentication, authorization enforcement, secret
storage, observability sinks, and platform bridges are separate work items.
A protocol declaration is not an implementation or a security boundary.
