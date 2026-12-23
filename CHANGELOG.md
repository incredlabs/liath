# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Security

- `liath-server` now listens on `127.0.0.1` by default and requires
  `Authorization: Bearer <token>` on every request. Set the token with
  `--token` or `LIATH_API_TOKEN`; otherwise a random one is printed at
  startup. `--no-auth` / `LIATH_NO_AUTH=1` turns the check off. Pass
  `--host 0.0.0.0` to accept remote connections as before.
- Lua queries run in a sandbox by default: no `io`, `debug`, `dofile`,
  `loadfile`, process or environment access through `os`, bytecode loading,
  native (C) modules, `python.eval`/`python.builtins`, or private attributes
  of Python objects. Pure-Lua modules can still be required; native modules
  such as `cjson` need the opt-out (or a pure-Lua alternative like `dkjson`). Use
  `Database(unsafe_lua=True)`, `LIATH_UNSAFE_LUA=1` or
  `liath-server --unsafe-lua` for the previous behaviour.
- Namespace names must be 1-64 letters, digits, `_` or `-`, starting with a
  letter or digit; `auth` is reserved. Existing namespaces with other names
  are skipped with a warning at startup (rename them in `metadata.json`).
- The file plugin only reads and writes inside its namespace folder, and the
  backup plugin only restores backups from its own backup folder.
- Password checks use a constant-time comparison. Legacy plaintext entries
  are replaced with a PBKDF2 hash on their next successful login.

### Fixed

- The `liath-server` console script now parses its command-line options and
  creates the database (it previously started without either).

### Added

- A common storage-backend interface for the LevelDB and RocksDB backends
  (RocksDB through the `rocksdb` extra).
- An MkDocs documentation site: getting started, plugin reference, tutorials,
  CLI and HTTP API reference.

### Changed

- AI dependencies (OpenAI, llama.cpp, fastembed, pandas, usearch) are now optional
  extras; the `llm` extra installs the LLM backends.
- The project moved to the incredlabs organisation; package metadata and docs
  links point there.
- The license metadata and README now say GPL-3.0, matching the LICENSE file.
  Version 0.1.0 on PyPI was labelled MIT.

## [0.1.0] - 2025-08-22

### Added

- First PyPI release: an embeddable key-value database queried with sandboxed Lua,
  usable in-process (`EmbeddedLiath`), over HTTP, or from the `liath-cli` command.
- Plugins for embeddings, vector search, LLM calls, caching, files, backup and
  monitoring.
- LevelDB storage.

[Unreleased]: https://github.com/incredlabs/liath/compare/0.1.0...HEAD
[0.1.0]: https://github.com/incredlabs/liath/releases/tag/0.1.0
