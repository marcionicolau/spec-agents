# Changelog

## [0.3.0](https://github.com/marcionicolau/spec-agents/compare/lakehouse-v0.2.1...lakehouse-v0.3.0) (2026-12-23)


### ⚠ BREAKING CHANGES

* **agent-fabric:** LiteLLMProxyBackend, the litellm dependency, config/litellm_config.yaml and the LITELLM_* variables are removed. See docs/migration-litellm-removal.md.

### Features

* **agent-fabric:** replace LiteLLM+Ollama with vendored llm-host ([#216](https://github.com/marcionicolau/spec-agents/issues/216)) ([f54a014](https://github.com/marcionicolau/spec-agents/commit/f54a014a5b608261171568ce81cb789d2ef0539c))

## [0.2.1](https://github.com/marcionicolau/spec-agents/compare/lakehouse-v0.2.0...lakehouse-v0.2.1) (2026-10-02)


### Bug Fixes

* document the spec-agents-* distribution names in the package READMEs ([#96](https://github.com/marcionicolau/spec-agents/issues/96)) ([fffad88](https://github.com/marcionicolau/spec-agents/commit/fffad88e5c8405bb01c7d9dddf66b7cf52a13e28)), closes [#76](https://github.com/marcionicolau/spec-agents/issues/76)

## [0.2.0](https://github.com/marcionicolau/spec-agents/compare/lakehouse-v0.1.0...lakehouse-v0.2.0) (2026-10-02)


### Features

* **agent-fabric:** core/pack API level contract ([#75](https://github.com/marcionicolau/spec-agents/issues/75)) ([d880a74](https://github.com/marcionicolau/spec-agents/commit/d880a744481b888e1e435a1c0d482e44fa942e03)), closes [#20](https://github.com/marcionicolau/spec-agents/issues/20)
* **agent-fabric:** define the public API surface with __all__, fix __version__ ([#57](https://github.com/marcionicolau/spec-agents/issues/57)) ([c9ab564](https://github.com/marcionicolau/spec-agents/commit/c9ab56432fb2e95c5f1a1ebd9428a23c42b9d89f)), closes [#56](https://github.com/marcionicolau/spec-agents/issues/56)

## [0.1.0](https://github.com/marcionicolau/spec-agents/compare/lakehouse-v0.0.1...lakehouse-v0.1.0) (2026-10-01)


### Features

* **agent-fabric:** enforce architecture boundaries and type-check the core; fix live view crash ([#38](https://github.com/marcionicolau/spec-agents/issues/38)) ([45b277f](https://github.com/marcionicolau/spec-agents/commit/45b277f586b14bf966d13f3eaacb66df52f5649b))
