# Changelog

## [0.4.0](https://github.com/marcionicolau/spec-agents/compare/coworker-v0.3.0...coworker-v0.4.0) (2026-12-23)


### ⚠ BREAKING CHANGES

* **agent-fabric:** LiteLLMProxyBackend, the litellm dependency, config/litellm_config.yaml and the LITELLM_* variables are removed. See docs/migration-litellm-removal.md.

### Features

* **agent-fabric:** replace LiteLLM+Ollama with vendored llm-host ([#216](https://github.com/marcionicolau/spec-agents/issues/216)) ([f54a014](https://github.com/marcionicolau/spec-agents/commit/f54a014a5b608261171568ce81cb789d2ef0539c))

## [0.3.0](https://github.com/marcionicolau/spec-agents/compare/coworker-v0.2.3...coworker-v0.3.0) (2026-10-08)


### Features

* **coworker:** context artifact type + draft_edits prompt step ([#146](https://github.com/marcionicolau/spec-agents/issues/146)) ([493ccc3](https://github.com/marcionicolau/spec-agents/commit/493ccc3390ef85d9809754f2d990f5e612741be8))


### Bug Fixes

* **coworker:** narrow optional edits before enumerate in patch_propose ([#149](https://github.com/marcionicolau/spec-agents/issues/149)) ([a9e1924](https://github.com/marcionicolau/spec-agents/commit/a9e1924030ace2b293246af6205b8d7451901f7d))

## [0.2.3](https://github.com/marcionicolau/spec-agents/compare/coworker-v0.2.2...coworker-v0.2.3) (2026-10-07)


### Bug Fixes

* **coworker:** located errors for malformed context in context_pack/code_review ([#141](https://github.com/marcionicolau/spec-agents/issues/141)) ([19808b5](https://github.com/marcionicolau/spec-agents/commit/19808b5fb8c9c4168248b5cf220d96c1ee5a45e2))

## [0.2.2](https://github.com/marcionicolau/spec-agents/compare/coworker-v0.2.1...coworker-v0.2.2) (2026-10-07)


### Bug Fixes

* **coworker:** report a malformed patch_propose context as a located error ([#135](https://github.com/marcionicolau/spec-agents/issues/135)) ([aab7582](https://github.com/marcionicolau/spec-agents/commit/aab7582d1e518dc70dee25564032c24cc2a31233)), closes [#129](https://github.com/marcionicolau/spec-agents/issues/129)

## [0.2.1](https://github.com/marcionicolau/spec-agents/compare/coworker-v0.2.0...coworker-v0.2.1) (2026-10-02)


### Bug Fixes

* document the spec-agents-* distribution names in the coworker and text-pack READMEs ([#101](https://github.com/marcionicolau/spec-agents/issues/101)) ([361c412](https://github.com/marcionicolau/spec-agents/commit/361c41276a23587808cd48f91953b9b132dbffba)), closes [#76](https://github.com/marcionicolau/spec-agents/issues/76)

## [0.2.0](https://github.com/marcionicolau/spec-agents/compare/coworker-v0.1.0...coworker-v0.2.0) (2026-10-02)


### Features

* **agent-fabric:** core/pack API level contract ([#75](https://github.com/marcionicolau/spec-agents/issues/75)) ([d880a74](https://github.com/marcionicolau/spec-agents/commit/d880a744481b888e1e435a1c0d482e44fa942e03)), closes [#20](https://github.com/marcionicolau/spec-agents/issues/20)
* **agent-fabric:** define the public API surface with __all__, fix __version__ ([#57](https://github.com/marcionicolau/spec-agents/issues/57)) ([c9ab564](https://github.com/marcionicolau/spec-agents/commit/c9ab56432fb2e95c5f1a1ebd9428a23c42b9d89f)), closes [#56](https://github.com/marcionicolau/spec-agents/issues/56)

## [0.1.0](https://github.com/marcionicolau/spec-agents/compare/coworker-v0.0.1...coworker-v0.1.0) (2026-10-01)


### Features

* **agent-fabric:** enforce architecture boundaries and type-check the core; fix live view crash ([#38](https://github.com/marcionicolau/spec-agents/issues/38)) ([45b277f](https://github.com/marcionicolau/spec-agents/commit/45b277f586b14bf966d13f3eaacb66df52f5649b))
