# AI Self-Healing Colab Sessions

## Scope and operating model

This project does not use a VPS. The Colab runtime remains the compute worker and, in the planned MCP deployment, also hosts the MCP server. The Android application remains the independent account/session manager.

The first recovery layer is implemented in the Android app because a process hosted inside a terminated Colab runtime cannot restart itself. The app can still call the official Colab API using the saved Google account's supported authorization flow.

## Recovery behavior

1. When a Jupyter connection fails, refresh the runtime through the official Colab API.
2. If the runtime still exists, fetch fresh `connectionInfo` and reconnect. Proxy tokens are short-lived and are never persisted or logged.
3. If the runtime no longer exists, report that state. A replacement runtime may only be created when the user has explicitly enabled/authorized that action and a valid eligible runtime specification is supplied.
4. A replacement runtime is a new compute environment. The old kernel, process memory, temporary `/content` files, and in-flight execution state cannot be restored. Persistent files in mounted Google Drive remain the recovery source.
5. Never automatically retry a non-idempotent Python script after a disconnect. First inspect task state or ask for confirmation to avoid duplicate side effects.

## MCP availability limitation

With no VPS, an MCP server hosted only inside Colab is unavailable while that runtime is stopped. An AI client cannot call a dead MCP endpoint to ask it to restart itself. The Android app is the independent recovery control plane; it must restore/create the Colab runtime and start the MCP server again.

A fully autonomous external AI-triggered recovery still requires a reachable control channel independent of Colab (for example, an Android-hosted relay or another user-controlled always-on endpoint). This project does not silently introduce such a service or claim that external AI can currently wake a terminated runtime.

## Implemented foundation

- `ColabSessionRecoveryService` checks whether the previous runtime still exists.
- Existing runtimes are refreshed using `runtimes.get`, which obtains fresh Jupyter connection information.
- Replacement runtime creation is opt-in and requires an explicit eligible runtime specification.
- Recovery outcomes distinguish reconnected, recreated, missing, and failed states.
- Unit tests cover the recovery decision paths.

## Not yet implemented

- MCP server process and authenticated public HTTPS transport.
- Android UI/watchdog integration that invokes the recovery service after a Jupyter failure.
- MCP restart/bootstrap on a replacement runtime.
- Durable execution checkpoints and safe resume policies.
- External AI client registration and end-to-end integration tests.

These items remain separate milestones. The existing Jupyter execution path is unchanged.
