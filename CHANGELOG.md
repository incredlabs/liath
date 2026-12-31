# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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

### Fixed

- `return_format="markdown"` works for lists and scalars, and bullets every list item (#29).

## [0.1.0] - 2025-08-22

### Added

- First PyPI release: an embeddable key-value database queried with sandboxed Lua,
  usable in-process (`EmbeddedLiath`), over HTTP, or from the `liath-cli` command.
- Plugins for embeddings, vector search, LLM calls, caching, files, backup and
  monitoring.
- LevelDB storage.

[Unreleased]: https://github.com/incredlabs/liath/compare/0.1.0...HEAD
[0.1.0]: https://github.com/incredlabs/liath/releases/tag/0.1.0
