# Distribuição do Harness Base PME

> Estratégia de instalação para PMEs com baixa expertise técnica.

## Visão Geral

O Harness Base PME é distribuído por dois canais principais, cobrindo os três sistemas operacionais mais comuns em empresas brasileiras:

| Canal | SO | Mecanismo | Público-alvo |
|-------|-----|-----------|--------------|
| **Instalador GUI** | Windows | `harness-setup.exe` (Inno Setup 7) | PMEs sem equipe de TI |
| **One-liner bash** | Linux / macOS | `curl \| bash` | Desenvolvedores e equipes técnicas |

### Por que dois canais?

- **Windows (75%+ das PMEs brasileiras):** Usuários não tienen experiência com terminal. Um instalador GUI com wizard passo-a-passo é essencial.
- **Linux/macOS:** Terminal é o padrão. Um `curl | bash` é rápido, reproduzível e sem overhead visual.

---

## 0. Deploy de produção (Docker) — referência canônica

Os dois instaladores acima são o caminho de **entrada** do produto. O deploy
com Docker é o caminho de **operação** e o que a equipe de TI precisa conhecer
para manter a instalação no ar. É o mesmo Compose validado no CI
(job `deploy`, T190) e exercitado pelo smoke de release (T194).

```bash
# 0) configuração de produção (o guard T175 recusa chave/senha de exemplo)
cp .env.example .env
#    edite: DJANGO_SECRET_KEY (50+ chars), POSTGRES_PASSWORD, ALLOWED_HOSTS,
#           DEBUG=False, HARNESS_VERSION=<mesma de pyproject.toml>
$EDITOR .env

# 1) build da imagem com a tag do release
HARNESS_VERSION=1.2.0 docker compose build app
# A tag da imagem é sempre harness-base-pme:<HARNESS_VERSION> (ex.: 1.2.0).
# O nome da imagem já carrega a versão: nunca usar :latest em produção.

# 2) banco + janela de migrations (serviço one-shot, antes de qualquer tráfego)
docker compose up -d postgres
docker compose run --rm migrate

# 3) app + worker + beat dos agendamentos
docker compose up -d app celery celery-beat

# 4) verificação
curl -s http://127.0.0.1:8000/health/   # {"status":"ok","versao":"1.2.0",...}
```

Regras que evitam susto em produção:

| Tema | Regra |
|------|-------|
| Versão | `HARNESS_VERSION` no `.env` = `version` do `pyproject.toml` = tag `vX.Y.Z` do git. `/health/` devolve a versão para identificar o deploy. |
| Config insegura | `SECRET_KEY` curta/placeholder, `ALLOWED_HOSTS` curinga, SQLite ou senha trivial derrubam o startup com mensagem explícita (T175). |
| Ordem de subida | `migrate` roda e **precisa sair com 0**; `app`/`celery` só sobem com `service_completed_successfully` (T173). |
| Agendamentos | `celery-beat` é quem roda `CELERY_BEAT_SCHEDULE` (agendamentos de agentes, sweeper, RAG, orçamento, compliance diária) (T174). |
| Portas | Só o `app` publica porta. Para acessar banco/Redis/Phoenix do host em desenvolvimento: `-f docker-compose.dev.yml` (T177). |
| Segredos | `VAULT_MODE=mock` fora de `DEBUG` é recusado; BYOK só funciona com adaptador real (T176). |
| Backupe | Ver `docs/operacao.md` (T197) — `pg_dump` por tenant e por volume. |
| Upgrade | Ver `docs/operacao.md` (T198) — ordem migrate → app, com rollback por tag. |
| Smoke de release | `scripts/smoke_release.sh` (T194) valida build, migrate, health, estáticos e chat autenticado. |

---

### Versionamento da imagem Docker (regra global)

A imagem do Harness Base PME deve sempre ser publicada com uma tag de versão semântica, nunca com `:latest` em produção.

| Item | Regra |
|------|-------|
| Nome da imagem | `harness-base-pme` |
| Tag | `harness-base-pme:<MAJOR>.<MINOR>.<PATCH>` (ex.: `harness-base-pme:1.2.0`) |
| Fonte da versão | `version` do `pyproject.toml` = `HARNESS_VERSION` no `.env` = tag `vX.Y.Z` do git |
| Como construir | `HARNESS_VERSION=1.2.0 docker compose build app` |
| Onde aparece | Sidebar da UI (`v{{ site_versao }}`), endpoint `GET /health/` (`"versao"`), e tag da imagem no Docker Compose |

> Nunca use `:latest` em produção. O rollback por tag (T198) só é confiável se cada imagem tem uma tag única e imutável.

---

## 1. Instalador GUI — Windows (harness-setup.exe)

### Tecnologia

**Inno Setup 7 (64-bit)** — o mesmo usado por Git for Windows e VS Code.

- Gratuito para uso (licença comercial solicitada, não obrigatória)
- Script em Pascal, bem documentado
- Gera `.exe` nativo Windows
- Suporte a `/VERYSILENT` para instalação automatizada (empresas com TI)

### Experiência do Usuário

```
1. Usuário baixa harness-setup.exe do GitHub Releases ou site
2. Clica duas vezes (como qualquer programa)
3. Wizard GUI aparece com 7 páginas:

   ┌─────────────────────────────────────────────────┐
   │  Harness Base PME — Instalador                  │
   │                                                  │
   │  [1] Boas-vindas e requerimentos                │
   │  [2] Aceite da licença (GPL v3)                 │
   │  [3] Verificação do WSL2                        │
   │  [4] Instalação do Ubuntu                       │
   │  [5] Instalação do Docker Desktop               │
   │  [6] Configuração do ambiente                   │
   │  [7] Concluído — atalho na área de trabalho     │
   │                                                  │
   │         [ ← Voltar ]    [ Avançar → ]           │
   └─────────────────────────────────────────────────┘

4. Se reinício for necessário (WSL2):
   → Usuário clica "Sim"
   → Após reinício, o wizard continua automaticamente (RunOnce)
5. Ao final: atalho "Harness PME" na área de trabalho
6. Duplo-clique no atalho → app abre no navegador
```

### Páginas do Wizard

#### Página 1 — Boas-vindas

```
┌─────────────────────────────────────────────────────┐
│                                                     │
│    Bem-vindo ao instalador do Harness Base PME      │
│                                                     │
│    Este assistente vai configurar tudo que você      │
│    precisa para usar a plataforma de agentes de      │
│    IA da sua empresa.                               │
│                                                     │
│    Requerimentos:                                   │
│    • Windows 10 (2004+) ou Windows 11               │
│    • 8 GB de RAM (recomendado)                      │
│    • 10 GB de espaço em disco                       │
│    • Conexão com a internet                         │
│                                                     │
│    O processo leva aproximadamente 10-15 minutos.    │
│                                                     │
│                          [ Avançar → ]              │
└─────────────────────────────────────────────────────┘
```

#### Página 2 — Licença

```
┌─────────────────────────────────────────────────────┐
│                                                     │
│    Licença GNU General Public License v3.0          │
│                                                     │
│    [Área de texto com a licença GPL v3]             │
│                                                     │
│    ☐ Eu aceito os termos da licença                 │
│                                                     │
│                          [ Avançar → ]              │
└─────────────────────────────────────────────────────┘
```

#### Página 3 — WSL2

```
┌─────────────────────────────────────────────────────┐
│                                                     │
│    Verificando o Subsistema para Linux (WSL2)...    │
│                                                     │
│    Status: ✓ Detectado / ✗ Não encontrado           │
│                                                     │
│    O WSL2 é necessário para rodar os serviços       │
│    do sistema (banco de dados, etc).                │
│                                                     │
│    [Se não encontrado]:                             │
│    O instalador vai habilitar o WSL2 automaticamente│
│    e reiniciar o PC quando necessário.              │
│                                                     │
│    [Se reinício necessário]:                        │
│    ⚠ O PC precisa reiniciar para continuar.         │
│    O instalação continuará automaticamente.         │
│                                                     │
│                  [ Sim, reiniciar ]                  │
└─────────────────────────────────────────────────────┘
```

#### Página 4 — Ubuntu

```
┌─────────────────────────────────────────────────────┐
│                                                     │
│    Instalando o Ubuntu no WSL2...                   │
│                                                     │
│    ████████████████████░░░░░░░  72%                 │
│                                                     │
│    O Ubuntu é o sistema operacional Linux que        │
│    rodará os serviços do Harness Base PME.          │
│                                                     │
│    Isso leva alguns minutos dependendo da sua        │
│    conexão com a internet.                          │
│                                                     │
└─────────────────────────────────────────────────────┘
```

#### Página 5 — Docker Desktop

```
┌─────────────────────────────────────────────────────┐
│                                                     │
│    Instalando o Docker Desktop...                   │
│                                                     │
│    ████████████████████████░░░  85%                 │
│                                                     │
│    O Docker gerencia os containers dos serviços:    │
│    PostgreSQL, Redis, EpochDB e Phoenix.            │
│                                                     │
└─────────────────────────────────────────────────────┘
```

#### Página 6 — Configuração

```
┌─────────────────────────────────────────────────────┐
│                                                     │
│    Configurando o ambiente...                       │
│                                                     │
│    ✓ Dependências instaladas                        │
│    ✓ Banco de dados configurado                     │
│    ✓ Migrado para a versão atual                    │
│    ✓ Super administrador criado                     │
│                                                     │
│    Credenciais do super admin:                      │
│    Usuário: admin                                   │
│    Senha: [salva em local seguro]                   │
│                                                     │
│    ⚠ Guarde estas credenciais. Não há recuperação.  │
│                                                     │
└─────────────────────────────────────────────────────┘
```

#### Página 7 — Concluído

```
┌─────────────────────────────────────────────────────┐
│                                                     │
│    ✓ Instalação concluída com sucesso!              │
│                                                     │
│    Para usar o Harness Base PME:                    │
│                                                     │
│    1. Clique duas vezes no atalho "Harness PME"     │
│       na área de trabalho                           │
│    2. O navegador abrirá automaticamente            │
│    3. Faça login com as credenciais criadas         │
│                                                     │
│    URL: http://127.0.0.1:8000/                      │
│                                                     │
│    ☐ Iniciar o Harness PME agora                    │
│                                                     │
│                       [ Concluir ]                  │
└─────────────────────────────────────────────────────┘
```

### Detecção e Instalação Automática (Inno Setup — Pascal)

#### WSL2

```pascal
function IsWSL2Installed: Boolean;
var
  ResultCode: Integer;
begin
  Result := Exec(
    ExpandConstant('{sysnative}\wsl.exe'), '--status',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode
  ) and (ResultCode = 0);
end;

procedure EnableWSL2;
var
  ResultCode: Integer;
begin
  // Habilitar feature WSL
  Exec('dism.exe', '/online /enable-feature /featurename:Microsoft-Windows-Subsystem-Linux /all /norestart',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  
  // Habilitar VirtualMachinePlatform
  Exec('dism.exe', '/online /enable-feature /featurename:VirtualMachinePlatform /all /norestart',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  
  // WSL --install (baixa kernel + Ubuntu)
  Exec(ExpandConstant('{sysnative}\wsl.exe'), '--install --no-launch --web-download',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;
```

#### Ubuntu

```pascal
function IsUbuntuInstalled: Boolean;
var
  ResultCode: Integer;
  Output: AnsiString;
begin
  Exec(ExpandConstant('{sysnative}\wsl.exe'), '-l -q',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  // Verificar se "Ubuntu" está na saída
  Result := Pos('Ubuntu', GetOutputFromWsl) > 0;
end;
```

#### Docker Desktop

```pascal
function IsDockerDesktopInstalled: Boolean;
begin
  Result := RegKeyExists(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\Docker Desktop') or
    RegKeyExists(HKLM,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\Docker Desktop');
end;

procedure InstallDockerDesktop;
var
  ResultCode: Integer;
  InstallerPath: String;
begin
  InstallerPath := ExpandConstant('{tmp}\DockerDesktopInstaller.exe');
  
  // Download
  Exec('powershell.exe',
    '-Command "Invoke-WebRequest -Uri ' +
    '''https://desktop.docker.com/win/main/amd64/Docker Desktop Installer.exe'' ' +
    '-OutFile ''' + InstallerPath + '''"',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  
  // Instalação silenciosa
  Exec(InstallerPath,
    'install --quiet --accept-license --backend=wsl-2 --no-windows-containers',
    '', SW_SHOW, ewWaitUntilTerminated, ResultCode);
end;
```

#### Auto-start WSL2 no logon

```pascal
procedure CreateWSLAutoStartTask;
var
  ResultCode: Integer;
begin
  Exec('schtasks.exe',
    '/create /tn "HarnessPM-WSL-Start" ' +
    '/tr "wsl.exe --exec dbus-launch true" ' +
    '/sc onlogon /rl highest /f',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;
```

#### Continuação pós-reinício (RunOnce)

```pascal
procedure RegisterResumeAfterReboot;
begin
  RegWriteStringValue(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\RunOnce',
    'HarnessPM-Resume',
    ExpandConstant('"{app}\harness-setup.exe" /SILENT'));
end;
```

### Compilação do Instalador

```bash
# Instalar Inno Setup Compiler (Windows)
# Baixar de: https://jrsoftware.org/isinfo.php

# Compilar o script .iss
iscc windows/harness-setup.iss

# Resultado: windows/Output/harness-setup.exe
```

### Distribuição

```
GitHub Releases
├── v0.1.0
│   ├── harness-setup.exe          # Instalador Windows (GUI)
│   ├── harness-setup.exe.sha256   # Checksum
│   └── install.sh                 # One-liner Linux/macOS
└── v1.2.0
    └── ...
```

### Instalação Silenciosa (empresas com TI)

```powershell
# Para empresas que precisam implantar em máquinas gerenciadas
harness-setup.exe /VERYSILENT /NORESTART /SUPPRESSMSGBOXES
```

---

## 2. One-liner Bash — Linux / macOS

### Comando

```bash
# Linux / macOS — instalação rápida (modo dev)
curl -sSL https://raw.githubusercontent.com/.../harness-pme/main/install.sh | bash

# Modo completo (com Docker, PostgreSQL, EpochDB)
curl -sSL https://raw.githubusercontent.com/.../harness-pme/main/install.sh | bash -s -- --mode full
```

### Experiência do Usuário

```
$ curl -sSL https://raw.githubusercontent.com/.../install.sh | bash

=========================================
== Instalador do Harness Base PME ==
=========================================

Escolha o tipo de instalação:
  1) dev     → rápido, SQLite local
  2) full    → PostgreSQL, Redis, EpochDB, DuckDB

Digite 1 ou 2: 1

[1/6] Verificando uv...
  → uv não encontrado. Instalando...
  → uv instalado com sucesso.

[2/6] Copiando variáveis de ambiente...
  → .env criado a partir do modelo.

[3/6] Instalando dependências...
  → 127 pacotes instalados.

[4/6] Aplicando migrações...
  → 42 migrações aplicadas.

[5/6] Criando super admin...
  Nome de usuário: admin
  E-mail: admin@empresa.com
  Senha: ********
  → Super admin criado com sucesso.

[6/6] Validações finais...
  → Modo dev: instalação simplificada

=========================================
== Instalação concluída! ==

Acesse: http://127.0.0.1:8000/

Para iniciar o servidor:
  cd harness-pme
  uv run python manage.py runserver 127.0.0.1:8000

Guarde as credenciais do super admin em local seguro.
=========================================
```

### Fluxo do Script (install.sh)

```bash
#!/usr/bin/env bash
# install.sh — Instalador one-liner para Linux/macOS

set -euo pipefail

# ── Auto-heal CRLF (transporte via Windows) ──
if grep -q "$(printf '\r')" "$0" 2>/dev/null; then
  tmp=$(mktemp)
  tr -d '\r' < "$0" > "$tmp"
  chmod +x "$tmp"
  exec "$tmp" "$@"
fi

# ── Detecção de SO ──
detect_platform() {
  case "$(uname -s)" in
    Linux*)  echo "linux" ;;
    Darwin*) echo "macos" ;;
    *)       echo "unknown" ;;
  esac
}

# ── Funções auxiliares ──
install_uv() {
  curl -LsSf https://astral.sh/uv/install.sh | sh
  source ~/.bashrc  # ou ~/.zshrc
}

install_docker_linux() {
  # Ubuntu/Debian — APT oficial
  sudo apt-get update -qq
  sudo apt-get install -y ca-certificates curl gnupg
  sudo install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg | \
    sudo tee /etc/apt/keyrings/docker.asc
  # ... adicionar repositório, instalar docker-ce
}

install_docker_macos() {
  brew install --cask docker
}

# ── Fluxo principal ──
PLATFORM=$(detect_platform)
MODE="${1:-dev}"

echo "========================================="
echo "== Instalador do Harness Base PME =="
echo "== Plataforma: $PLATFORM | Modo: $MODE =="
echo "========================================="

# [1/6] uv
command -v uv >/dev/null 2>&1 || install_uv

# [2/6] .env
[ -f .env ] || cp .env.example .env

# [3/6] Docker (se modo full)
if [ "$MODE" = "full" ]; then
  command -v docker >/dev/null 2>&1 || {
    if [ "$PLATFORM" = "linux" ]; then
      install_docker_linux
    elif [ "$PLATFORM" = "macos" ]; then
      install_docker_macos
    fi
  }
  docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres redis phoenix
fi

# [4/6] Dependências
uv sync

# [5/6] Migração + super admin
uv run python manage.py migrate
uv run python manage.py createsuperuser

# [6/6] Pronto
echo "Acesse: http://127.0.0.1:8000/"
```

### Pré-requisitos Automáticos

O script instala automaticamente o que faltar:

| Componente | Linux | macOS | Como instala |
|------------|-------|-------|--------------|
| **uv** | `curl \| sh` | `curl \| sh` | Astral installer |
| **Python 3.13+** | Gerenciado pelo uv | Gerenciado pelo uv | `uv python install` |
| **Docker** (full) | APT oficial | Homebrew | Automático |
| **Git** | `apt install git` | `brew install git` | Automático |

---

## 3. Fluxo Completo — Comparação

```
┌──────────────────────────────────────────────────────────────┐
│                    USUÁRIO PME                               │
├──────────────────────────┬───────────────────────────────────┤
│      WINDOWS             │        LINUX / macOS              │
├──────────────────────────┼───────────────────────────────────┤
│                          │                                   │
│  Baixa harness-setup.exe │  Copia comando curl               │
│  do site/GitHub          │  do README                        │
│           │              │           │                       │
│           ▼              │           ▼                       │
│  Clica duas vezes        │  Cola no terminal                 │
│  (como qualquer .exe)    │  e pressiona Enter                │
│           │              │           │                       │
│           ▼              │           ▼                       │
│  Wizard GUI aparece      │  Script roda automaticamente      │
│  (7 páginas guiadas)     │  (10-15 minutos)                  │
│           │              │           │                       │
│           ▼              │           ▼                       │
│  Instala:                │  Instala:                         │
│  • WSL2                  │  • uv                             │
│  • Ubuntu                │  • Python (via uv)                │
│  • Docker Desktop        │  • Docker (se full)               │
│           │              │           │                       │
│           ▼              │           ▼                       │
│  Reinicia PC             │  Configura:                       │
│  (se necessário)         │  • .env                           │
│           │              │  • migrate                        │
│           ▼              │  • super admin                    │
│  Continua automatico     │           │                       │
│  (RunOnce)               │           ▼                       │
│           │              │  Mostra URL de acesso             │
│           ▼              │                                   │
│  Cria atalho             │                                   │
│  na área de trabalho     │                                   │
│           │              │                                   │
│           ▼              │                                   │
│  Usuário clica no atalho │                                   │
│  → app abre no browser   │                                   │
│                          │                                   │
└──────────────────────────┴───────────────────────────────────┘
```

---

## 4. Estrutura de Artefatos

### Repositório

```
harness-pme/
├── windows/
│   ├── harness-setup.iss          # Script Inno Setup (compila → .exe)
│   └── Output/                    # .exe gerado (não commitado)
├── install.sh                     # One-liner Linux/macOS
├── .gitattributes                 # Previne CRLF
├── scripts/
│   └── setup_leigo.sh             # Setup existente (mantido)
├── docs/
│   └── distribuicao.md            # Este documento
└── ...
```

### GitHub Releases

```
Releases → v0.1.0
├── harness-setup.exe              # Instalador Windows (15-20 MB)
├── harness-setup.exe.sha256       # Checksum SHA-256
├── install.sh                     # One-liner Linux/macOS
└── install.sh.sha256              # Checksum SHA-2-6
```

### Checksums

```bash
# Gerar checksums
sha256sum harness-setup.exe > harness-setup.exe.sha256
sha256sum install.sh > install.sh.sha256

# Verificar (usuário)
sha256sum -c harness-setup.exe.sha256
```

---

## 5. Segurança

### Integridade do Script

```bash
# O install.sh auto-detecta e corrige CRLF
if grep -q "$(printf '\r')" "$0" 2>/dev/null; then
  tmp=$(mktemp)
  tr -d '\r' < "$0" > "$tmp"
  chmod +x "$tmp"
  exec "$tmp" "$@"
fi
```

### Checksums Publicados

Cada release publica SHA-256 dos artefatos. Usuários podem verificar:

```bash
# Linux/macOS
curl -sSL https://raw.githubusercontent.com/.../install.sh.sha256
curl -sSL https://raw.githubusercontent.com/.../install.sh -o install.sh
sha256sum -c install.sh.sha256
```

### HTTPS Obrigatório

Todos os downloads usam HTTPS. O script recusa downloads HTTP.

---

## 6. Manutenção e Atualizações

### Instalador Windows

| Situação | Ação |
|----------|------|
| Nova versão do Harness | Usuário baixa novo `harness-setup.exe` e reinstala |
| Atualização do Docker Desktop | Docker Desktop atualiza silenciosamente |
| Atualização do WSL2 | `wsl --update` via Windows Update |

### One-liner Linux/macOS

| Situação | Ação |
|----------|------|
| Nova versão do Harness | Usuário roda o `curl` novamente |
| Atualização do uv | `uv self update` |
| Atualização do Docker | `apt upgrade docker-ce` ou `brew upgrade docker` |

### Futuro: Comando de Atualização

```bash
# Atualizar Harness (futuro)
harness update          # Windows (atalho)
harness-pme update      # Linux/macOS (comando)
```

---

## 7. Limitações Conhecidas

| Limitação | Impacto | Mitigação |
|-----------|---------|-----------|
| WSL2 requer reinício | Windows só | Script continua automaticamente (RunOnce) |
| Docker Desktop precisa de license | Empresas >250 funcs | Documentar alternativa: Docker Engine no WSL2 |
| macOS: Docker Desktop é pago | Time limitado | Alternativa: `colima` (gratuito, CLI) |
| Sem internet: instalação falha | ambientes isolados | Documentar requisito de rede |
| Antivírus pode bloquear WSL | Windows só | Documentar exclusões necessárias |

---

## 8. Roadmap

| Fase | Entrega | Status |
|------|---------|--------|
| Fase 1 | `install.sh` (Linux/macOS) | Planejado |
| Fase 2 | `harness-setup.iss` (Windows) | Planejado |
| Fase 3 | GitHub Releases com checksums | Planejado |
| Fase 4 | Comando `harness update` | Futuro |
| Fase 5 | Auto-update embutido | Futuro |
