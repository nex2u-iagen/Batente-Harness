# Changelog

Todas as mudanças relevantes deste projeto devem ser registradas aqui.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e o projeto adota versionamento semântico quando aplicável.

## [Unreleased]

### Added
- Documentação de piloto público: `SECURITY.md`, `CONTRIBUTING.md`, templates de issue/PR.
- README principal atualizado para release/piloto (arquitetura, módulos, setup, governança, avisos).

### Changed
- `scripts/setup_leigo.sh`: aviso final de produção corrigido para exigir `SANDBOX_PROVIDER` efêmero seguro (não vazio/docker).
- `docs/setup-leigo/*`: ajustes de consistência para modo full Docker, portas/rede interna e fluxo de migração.

### Fixed
- Correções de renderização do chat: normalização defensiva de conteúdo `[object Object]` (backend + template/marked).

## [0.2.15] - 2026-11-26

### Added
- Governança de IA, portal LGPD/compresa, observabilidade e hardening de produção (features 008/009 e trabalhos correlatos).
- EpochDB como banco único do RAG (feature 009).

### Notes
- Release em fase de piloto. Antes de uso público, validar smoke de release, backup/restore e configuração segura de produção.