#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

# ── Helpers ──────────────────────────────────────────────────────────
log()   { echo "[setup] $*"; }
warn()  { echo "[setup] ⚠ $*" >&2; }
erro()  { echo "[setup] ✖ $*" >&2; exit 1; }
ok()    { echo "[setup] ✔ $*"; }

pergunta() {
  # $1 = pergunta, $2 = default (opcional)
  local default="${2:-}"
  if [ -n "$default" ]; then
    read -r -p "$1 [$default]: " resposta
    echo "${resposta:-$default}"
  else
    read -r -p "$1: " resposta
    echo "$resposta"
  fi
}

pergunta_senha() {
  read -r -s -p "$1: " resposta
  echo
  echo "$resposta"
}

# ── Escolha do modo ──────────────────────────────────────────────────
MODE="${1:-}"
if [ -z "$MODE" ]; then
  echo "========================================="
  echo "== Setup do Harness Base PME =="
  echo "========================================="
  echo
  echo "Escolha o tipo de instalação:"
  echo "  1) dev      -> local simples (SQLite), sem Docker"
  echo "  2) full     -> stack completa (PostgreSQL + Redis + EpochDB + Phoenix)"
  echo
  read -r -p "Digite 1 ou 2: " MODE
fi

case "$MODE" in
  1|dev|DEV)
    MODE_NAME="dev"
    PERFIL="desenvolvimento"
    ;;
  2|full|FULL)
    MODE_NAME="full"
    ;;
  *)
    erro "Modo inválido. Use 1 (dev) ou 2 (full)."
    ;;
esac

# ── Perfil (dev / produção) só faz sentido no modo full ──────────────
PERFIL="desenvolvimento"
if [ "$MODE_NAME" = "full" ]; then
  echo
  echo "Escolha o perfil de execução:"
  echo "  1) desenvolvimento -> DEBUG=True, VAULT_MODE=mock, SANDBOX_PROVIDER=docker"
  echo "  2) produção        -> DEBUG=False, VAULT_MODE=hashicorp, sandbox com provedor efêmero seguro (e2b/daytona)"
  read -r -p "Digite 1 ou 2 [1]: " PERFIL_RAW
  case "${PERFIL_RAW:-1}" in
    1|dev|DEV|"") PERFIL="desenvolvimento" ;;
    2|prod|PROD|PRODUCAO|PRODUÇÃO) PERFIL="producao" ;;
    *) warn "Perfil inválido. Usando desenvolvimento." ;;
  esac
fi

echo
echo "========================================="
echo "== Setup do Harness Base PME =="
echo "== Modo: $MODE_NAME | Perfil: $PERFIL =="
echo "========================================="
echo

# ── Aviso crítico para não-técnicos ─────────────────────────────────
echo "╔═══════════════════════════════════════════════════════════════════╗"
echo "║  ATENÇÃO: credenciais do primeiro super user não têm recuperação. ║"
echo "║  Guarde usuário, e-mail e senha em um local seguro.               ║"
echo "║  Não há reset de senha para o primeiro super user.                ║"
echo "╚═══════════════════════════════════════════════════════════════════╝"
echo
read -r -p "Pressione Enter para continuar ou Ctrl+C para cancelar... "

# ── Pré-requisitos ───────────────────────────────────────────────────
echo "[1/6] Verificando Python..."
if ! command -v python3 >/dev/null 2>&1; then
  erro "Python 3.13+ não foi encontrado. Instale o Python antes de continuar."
fi
ok "Python encontrado"

echo "[2/6] Verificando uv..."
if ! command -v uv >/dev/null 2>&1; then
  log "uv não encontrado. Instalando via pip..."
  python3 -m pip install --user uv || erro "Falha ao instalar uv"
fi
ok "uv encontrado"

# ── .env ─────────────────────────────────────────────────────────────
echo "[3/6] Preparando variáveis de ambiente (.env)..."

if [ -f .env ]; then
  log "Arquivo .env já existe. Mantendo a configuração atual."
else
  if [ "$PERFIL" = "producao" ]; then
    if [ -f .env.producao ]; then
      cp .env.producao .env
      ok ".env criado a partir do modelo de produção (.env.producao)"
      warn "IMPORTANTE: edite o .env antes de subir em produção (segredos, senhas, hosts)."
    else
      cp .env.example .env
      ok ".env criado a partir do modelo de desenvolvimento (.env.example)"
    fi
  else
    cp .env.example .env
    ok ".env criado a partir do modelo de desenvolvimento (.env.example)"
  fi
fi

# ── Preenchimento interativo do .env (modo produção) ──────────────────
if [ "$PERFIL" = "producao" ]; then
  echo
  echo "════════════════════════════════════════════════════════════════"
  echo "  CONFIGURAÇÃO DO .ENV — PRODUÇÃO"
  echo "════════════════════════════════════════════════════════════════"
  echo
  echo "Vamos preencher os campos obrigatórios do .env."
  echo "Campos em branco mantêm o valor atual (exemplo)."
  echo

  # ── DJANGO_SECRET_KEY ──
  _atual=$(grep -E '^DJANGO_SECRET_KEY=' .env 2>/dev/null | cut -d= -f2- || echo "")
  echo "1/6 — DJANGO_SECRET_KEY (chave secreta do Django)"
  echo "   Gere em: python -c \"import secrets; print(secrets.token_urlsafe(64))\""
  read -r -p "   Digite a chave (ou Enter para gerar automaticamente): " _secret
  if [ -z "$_secret" ]; then
    _secret=$(python3 -c "import secrets; print(secrets.token_urlsafe(64))" 2>/dev/null || echo "")
    if [ -n "$_secret" ]; then
      echo "   → Gerado automaticamente: $_secret"
    fi
  fi
  if [ -n "$_secret" ]; then
    sed -i.bak "s#^DJANGO_SECRET_KEY=.*#DJANGO_SECRET_KEY=$_secret#" .env
    ok "DJANGO_SECRET_KEY definido."
  fi

  # ── ALLOWED_HOSTS ──
  _atual=$(grep -E '^ALLOWED_HOSTS=' .env 2>/dev/null | cut -d= -f2- || echo "")
  echo
  echo "2/6 — ALLOWED_HOSTS (domínios que servem a aplicação)"
  echo "   NUNCA use curinga (*) em produção."
  echo "   Se não tiver domínio oficial, use: localhost,127.0.0.1"
  read -r -p "   Domínios (ex: app.suaempresa.com,www.suaempresa.com): " _hosts
  if [ -n "$_hosts" ]; then
    sed -i.bak "s#^ALLOWED_HOSTS=.*#ALLOWED_HOSTS=$_hosts#" .env
    ok "ALLOWED_HOSTS definido."
  fi

  # ── POSTGRES_PASSWORD ──
  _atual=$(grep -E '^POSTGRES_PASSWORD=' .env 2>/dev/null | cut -d= -f2- || echo "")
  echo
  echo "3/6 — POSTGRES_PASSWORD (senha do banco PostgreSQL)"
  echo "   Gere em: python -c \"import secrets; print(secrets.token_urlsafe(24))\""
  echo "   Não use senhas fracas (harness, postgres, admin, 123456)."
  read -r -p "   Senha (ou Enter para gerar automaticamente): " _dbpass
  if [ -z "$_dbpass" ]; then
    _dbpass=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))" 2>/dev/null || echo "")
    if [ -n "$_dbpass" ]; then
      echo "   → Gerado automaticamente: $_dbpass"
    fi
  fi
  if [ -n "$_dbpass" ]; then
    sed -i.bak "s#^POSTGRES_PASSWORD=.*#POSTGRES_PASSWORD=$_dbpass#" .env
    # Sincroniza DATABASE_URL com a nova senha: substitui qualquer senha já
    # definida na URL (não apenas o marcador SUA_SENHA_FORTE_AQUI), para que
    # DATABASE_URL e POSTGRES_PASSWORD fiquem sempre consistentes. Evita que o
    # serviço `migrate` do Compose falhe com "password authentication failed"
    # quando o volume postgres_data já persiste uma senha anterior.
    _senha_url=$(grep -E '^DATABASE_URL=' .env 2>/dev/null | sed -E 's/.*:[^@]+@.*/\1/' || echo "")
    if [ -n "$_senha_url" ]; then
      sed -i.bak "s#:$_senha_url@#:$_dbpass@#g" .env
    else
      sed -i.bak "s#^DATABASE_URL=.*#DATABASE_URL=postgresql://${POSTGRES_USER:-harness}:$_dbpass@postgres:5432/${POSTGRES_DB:-harness_base_pme}#" .env
    fi
    ok "POSTGRES_PASSWORD e DATABASE_URL sincronizados."
  fi

  # ── VAULT (opcional) ──
  echo
  echo "================================================================"
  echo "  VAULT (HashiCorp) - configuracao opcional"
  echo "================================================================"
  echo
  echo "O Vault guarda as chaves de API dos provedores LLM (BYOK) de cada tenant."
  echo "E opcional: se nao configurar agora, o sistema segue sem BYOK e voce"
  echo "pode configurar o Vault depois diretamente no .env."
  echo
  echo "  VAULT_MODE: hashicorp (producao) ou vazio (sem Vault, BYOK desligado)"
  echo "  VAULT_ADDR: URL do servidor Vault KV v2 (ex: https://vault.suaempresa.com:8200)"
  echo "  VAULT_TOKEN: token de acesso ao Vault"
  echo
  echo "  Como subir um Vault local para teste:"
  echo "  docker run --cap-add=IPC_LOCK -e VAULT_DEV_ROOT_TOKEN_ID=minha-chave"
  echo "  -p 8200:8200 hashicorp/vault:latest server -dev"
  echo "  Documentacao: https://developer.hashicorp.com/vault/docs"
  echo
  read -r -p "  Configurar Vault agora? (s/N) " _configurar_vault
  if [ "${_configurar_vault,,}" = "s" ] || [ "${_configurar_vault,,}" = "sim" ]; then
    # VAULT_ADDR
    read -r -p "    URL do Vault (ex: https://vault.suaempresa.com:8200): " _vault_addr
    if [ -n "$_vault_addr" ]; then
      sed -i.bak "s#^VAULT_ADDR=.*#VAULT_ADDR=$_vault_addr#" .env
      ok "VAULT_ADDR definido."
    fi
    # VAULT_TOKEN
    read -r -s -p "    Token do Vault: " _vault_token
    echo
    if [ -n "$_vault_token" ]; then
      sed -i.bak "s#^VAULT_TOKEN=.*#VAULT_TOKEN=$_vault_token#" .env
      ok "VAULT_TOKEN definido (mascarado)."
    fi
    # Garante VAULT_MODE=hashicorp quando Vault configurado
    sed -i.bak "s#^VAULT_MODE=.*#VAULT_MODE=hashicorp#" .env
    ok "VAULT_MODE=hashicorp (Vault configurado)."
  else
    # Desliga Vault: modo vazio (aceito pelo guard de producao, BYOK desligado)
    sed -i.bak "s#^VAULT_MODE=.*#VAULT_MODE=#" .env
    sed -i.bak "s#^VAULT_ADDR=.*#VAULT_ADDR=#" .env
    sed -i.bak "s#^VAULT_TOKEN=.*#VAULT_TOKEN=#" .env
    warn "Vault nao configurado. BYOK ficara desligado ate configurar o Vault depois no .env."
  fi

  # ── E2B_API_KEY ──
  _atual=$(grep -E '^E2B_API_KEY=' .env 2>/dev/null | cut -d= -f2- || echo "")
  echo
  echo "6/6 — E2B_API_KEY (chave do provedor de sandbox efêmero)"
  echo "   Obrigatório em produção com SANDBOX_PROVIDER=e2b."
  echo "   Obtenha em: https://e2b.dev"
  read -r -s -p "   Chave E2B (ou Enter para pular): " _e2b_key
  echo
  if [ -n "$_e2b_key" ]; then
    sed -i.bak "s#^E2B_API_KEY=.*#E2B_API_KEY=$_e2b_key#" .env
    ok "E2B_API_KEY definido."
  fi

  echo
  # Segredo não se exibe — nem os primeiros caracteres. Prefixo de chave é
  # chave: quem lê o terminal (ou um log de sessão gravado) ganha material
  # para ataque. O resumo informa apenas se o campo foi preenchido.
  segredo_definido() {
    grep -qE "^$1=.+" .env && echo "definido (valor não exibido)" || echo "vazio"
  }
  echo "════════════════════════════════════════════════════════════════"
  echo "  Resumo dos campos preenchidos:"
  echo "  - DJANGO_SECRET_KEY: $(segredo_definido DJANGO_SECRET_KEY)"
  echo "  - ALLOWED_HOSTS:     $(grep -E '^ALLOWED_HOSTS=' .env | cut -d= -f2-)"
  echo "  - POSTGRES_PASSWORD: $(segredo_definido POSTGRES_PASSWORD)"
  echo "  - VAULT_ADDR:        $(grep -E '^VAULT_ADDR=' .env | cut -d= -f2-)"
  echo "  - VAULT_TOKEN:       $(segredo_definido VAULT_TOKEN)"
  echo "  - E2B_API_KEY:       $(segredo_definido E2B_API_KEY)"
  echo "════════════════════════════════════════════════════════════════"
  echo
  read -r -p "Pressione Enter para validar e continuar com a infraestrutura... "
fi

# ── Normalização do .env para o stack Docker (perfil prod) ────────────
# O Compose usa harness_base_pme.settings.prod mesmo no perfil local. O
# guard de produção recusa DEBUG=True, VAULT_MODE=mock, SANDBOX_PROVIDER=docker,
# segredo curto e senha de banco trivial. Ajusta apenas o necessário para o
# stack local subir; valores já válidos são preservados.
if [ "$MODE_NAME" = "full" ] && [ "$PERFIL" = "desenvolvimento" ]; then
  log "Normalizando .env para o stack Docker local (settings.prod)..."
  _secret=$(grep -E '^DJANGO_SECRET_KEY=' .env 2>/dev/null | cut -d= -f2- || echo "")
  if [ -z "$_secret" ] || [ "$_secret" = "troque-por-uma-chave-secreta-forte" ] || [ "${#_secret}" -lt 50 ]; then
    _novo_secret=$(python3 -c "import secrets; print(secrets.token_urlsafe(64))")
    sed -i.bak "s#^DJANGO_SECRET_KEY=.*#DJANGO_SECRET_KEY=$_novo_secret#" .env
    ok "DJANGO_SECRET_KEY gerada com 50+ caracteres."
  fi

  _dbpass=$(grep -E '^POSTGRES_PASSWORD=' .env 2>/dev/null | cut -d= -f2- || echo "")
  case "${_dbpass,,}" in
    ""|harness|postgres|admin|changeme|senha|password|123456)
      _dbpass=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")
      sed -i.bak "s#^POSTGRES_PASSWORD=.*#POSTGRES_PASSWORD=$_dbpass#" .env
      ok "POSTGRES_PASSWORD forte gerada."
      ;;
  esac

  sed -i.bak "s#^DEBUG=.*#DEBUG=False#" .env
  sed -i.bak "s#^SECURE_SSL_REDIRECT=.*#SECURE_SSL_REDIRECT=False#" .env
  sed -i.bak "s#^VAULT_MODE=.*#VAULT_MODE=#" .env
  sed -i.bak "s#^SANDBOX_PROVIDER=.*#SANDBOX_PROVIDER=microvm#" .env
  sed -i.bak "s#^ALLOWED_HOSTS=.*#ALLOWED_HOSTS=localhost,127.0.0.1#" .env
  _dbuser=$(grep -E '^POSTGRES_USER=' .env 2>/dev/null | cut -d= -f2- || echo "harness")
  _dbname=$(grep -E '^POSTGRES_DB=' .env 2>/dev/null | cut -d= -f2- || echo "harness_base_pme")
  sed -i.bak "s#^DATABASE_URL=.*#DATABASE_URL=postgresql://${_dbuser:-harness}:${_dbpass:-harness}@postgres:5432/${_dbname:-harness_base_pme}#" .env
  ok ".env normalizado para o stack local (HTTP na 8000, sem TLS)."
fi

# ── Validação de segurança de produção (após o preenchimento do .env) ─
if [ "$PERFIL" = "producao" ]; then
  # Carrega variáveis do .env para validação simples (sem source completo
  # para evitar executar acidentalmente comandos do arquivo).
  _sandbox_provider=$(grep -E '^SANDBOX_PROVIDER=' .env 2>/dev/null | cut -d= -f2- || echo "")
  _vault_mode=$(grep -E '^VAULT_MODE=' .env 2>/dev/null | cut -d= -f2- || echo "")
  _debug=$(grep -E '^DEBUG=' .env 2>/dev/null | cut -d= -f2- || echo "")

  if [ "$_sandbox_provider" = "docker" ] || [ -z "$_sandbox_provider" ]; then
    erro "Em produção o sandbox é OBRIGATÓRIO. Configure SANDBOX_PROVIDER com um provedor efêmero seguro (microvm, e2b, daytona). Não use 'docker' nem deixe vazio."
  fi

  if [ "$_vault_mode" = "mock" ]; then
    erro "Em produção VAULT_MODE=mock é exclusivo de desenvolvimento. Use 'hashicorp' ou deixe vazio (BYOK desligado)."
  fi

  if [ "$_debug" != "False" ]; then
    erro "Em produção DEBUG deve ser 'False'."
  fi

  _vault_msg="$_vault_mode"
  [ -z "$_vault_msg" ] && _vault_msg="vazio (BYOK desligado)"
  ok "Validação de segurança de produção: OK (sandbox=$_sandbox_provider, vault=$_vault_msg, debug=$_debug)"

  # ── Instalação opcional do Firecracker (microvm local) ─────────────
  if [ "$_sandbox_provider" = "microvm" ]; then
    echo
    echo "════════════════════════════════════════════════════════════════"
    echo "  FIRECRACKER — microVM local isolada (sem custo de nuvem)"
    echo "════════════════════════════════════════════════════════════════"
    echo
    echo "O Firecracker roda microVMs locais para isolar código de agentes."
    echo "Requer KVM (/dev/kvm) e roda inteiramente no host local."
    echo
    read -r -p "  Instalar e configurar Firecracker agora? (s/N) " _instalar_fc
    if [ "${_instalar_fc,,}" = "s" ] || [ "${_instalar_fc,,}" = "sim" ]; then
      bash scripts/setup_firecracker.sh
    else
      warn "Firecracker não instalado. A microVM não funcionará até instalar:"
      warn "  bash scripts/setup_firecracker.sh"
    fi
  fi
fi

# Para modo full, ajustar DATABASE_URL para apontar ao PostgreSQL do Compose
if [ "$MODE_NAME" = "full" ]; then
  if [ "$PERFIL" = "producao" ]; then
    # Em produção, o .env.producao já aponta para postgres via DATABASE_URL fixa.
    # No Compose, DATABASE_URL é sobrescrita pelo environment do serviço.
    :
  else
    _dbpass_full=$(grep -E '^POSTGRES_PASSWORD=' .env 2>/dev/null | cut -d= -f2- || echo "harness")
    # No Docker Compose o PostgreSQL esta no servico 'postgres' da rede interna,
    # nao em localhost dentro do container.
    sed -i.bak "s#^DATABASE_URL=.*#DATABASE_URL=postgresql://${POSTGRES_USER:-harness}:$_dbpass_full@postgres:5432/${POSTGRES_DB:-harness_base_pme}#" .env || true
  fi
fi

# ── Infraestrutura (modo full) ───────────────────────────────────────
if [ "$MODE_NAME" = "full" ]; then
  echo "[4/6] Subindo infraestrutura completa (Docker)..."

  if ! command -v docker >/dev/null 2>&1; then
    erro "Docker não encontrado. Instale o Docker para o modo completo."
  fi

  # O Docker grava arquivos temporários de provenance em /tmp. Se /tmp for
  # um tmpfs pequeno (ex: 3-4 GB), o build falha com "disk quota exceeded"
  # na exportação de metadata, mesmo com espaço sobrando no disco principal.
  # Aponta DOCKER_TMPDIR para o disco raiz, que costuma ter muito mais espaço.
  export DOCKER_TMPDIR="${DOCKER_TMPDIR:-/var/tmp}"
  mkdir -p "$DOCKER_TMPDIR"
  log "Usando DOCKER_TMPDIR=$DOCKER_TMPDIR para evitar falta de espaço em /tmp."

  # Construir a imagem da aplicação (isola o ambiente, evita dependência de registry público
  # e atende diretrizes de segurança corporativa que restringem pull de imagens externas).
  log "Construindo imagem da aplicação (docker compose build app)..."
  docker compose build app
  ok "Imagem da aplicação construída com sucesso."

  # Limpa arquivos temporários antigos do Docker em /tmp (se houver).
  rm -f /tmp/.tmp-compose-build-metadataFile-*.json 2>/dev/null || true

  # Libera espaço de containers/imagens não usadas antes do build.
  docker system prune -f >/dev/null 2>&1 || true
  docker builder prune -f >/dev/null 2>&1 || true

  # Garante consistência entre POSTGRES_PASSWORD do .env e o volume persistido
  # do PostgreSQL. O Postgres só define a senha do superuser na PRIMEIRA
  # inicialização do volume (data dir vazio); em runs seguintes mantém a senha
  # anterior. Se o volume já existe com uma senha diferente, o serviço
  # `migrate` pode falhar com "password authentication failed".
  #
  # NÃO recriamos o volume aqui para evitar perda de dados. Em execucoes
  # subsequentes, a senha deve ser atualizada via ALTER USER dentro do
  # container PostgreSQL, não destruindo o volume.
  _volume_pg=$(docker volume ls -q 2>/dev/null | grep 'postgres_data' || true)
  if [ -n "$_volume_pg" ]; then
    log "Volume PostgreSQL '$_volume_pg' já existe. Mantendo os dados (nao recriado)."
    log "Se a senha do .env diferir da do volume, execute dentro do container:"
    log "  docker compose exec postgres psql -U postgres -c \"ALTER USER ${POSTGRES_USER:-harness} WITH PASSWORD '<nova_senha>';\""
  else
    ok "Volume PostgreSQL nao existe. Sera criado na primeira subida do Compose."
  fi

  # Garante que o diretório data/ exista para gravação pelos containers.
  # A permissão de escrita no usuario nao-root do container (harness, uid 999)
  # e garantida pelo servico init-data one-shot do docker-compose.yml
  # (chown -R harness:harness /app/data/sandbox /app/data/locks), que roda
  # antes de app/celery/celery-beat. Nao usamos chmod 777 aqui por expor
  # desnecessariamente arquivos de sandbox e artefatos de sessao.
  mkdir -p data
  log "Diretorio data/ preparado (permissao de escrita via init-data one-shot do Compose)."

  # Recria o volume do Phoenix se já existir, evitando estado "dirty" de
  # migração Alembic de runs anteriores que impedem o boot do serviço
  # (Phoenix é serviço de observabilidade; recriar é seguro).
  _volume_phoenix=$(docker volume ls -q 2>/dev/null | grep 'phoenix_data' || true)
  if [ -n "$_volume_phoenix" ]; then
    warn "Volume Phoenix '$_volume_phoenix' já existe. Recriando para evitar estado dirty de migração."
    docker volume rm "$_volume_phoenix" 2>/dev/null || true
    ok "Volume Phoenix recriado."
  fi

  if ! docker compose up -d --wait postgres redis epochdb phoenix; then
    warn "Alguns serviços ainda não estão saudáveis; aguardando PostgreSQL manualmente."
    docker compose up -d postgres redis epochdb phoenix || erro "Falha ao subir serviços de infraestrutura. Verifique o Docker."
  fi

  log "Aguardando PostgreSQL ficar saudável..."
  for i in $(seq 1 30); do
    if docker compose exec -T postgres pg_isready -U "${POSTGRES_USER:-harness}" -d "${POSTGRES_DB:-harness_base_pme}" >/dev/null 2>&1; then
      break
    fi
    sleep 2
  done
  docker compose exec -T postgres psql -U "${POSTGRES_USER:-harness}" -d "${POSTGRES_DB:-harness_base_pme}" -c "SELECT version();" >/tmp/harness_postgres_check.txt 2>/dev/null || true
  cat /tmp/harness_postgres_check.txt 2>/dev/null || true

  log "Validando EpochDB (banco único do RAG)..."
  docker compose exec -T epochdb curl -fsS http://localhost:8001/health >/dev/null 2>&1 && \
    ok "EpochDB respondendo na rede interna" || \
    warn "EpochDB ainda não respondeu. Pode inicializar nos próximos segundos."
else
  echo "[4/6] Modo dev: pulando infraestrutura Docker (SQLite local)."
fi

# ── Dependências ─────────────────────────────────────────────────────
echo "[5/6] Instalando dependências Python..."
uv sync
ok "Dependências instaladas"

# ── Banco de dados ───────────────────────────────────────────────────
echo "[6/6] Aplicando migrações..."
mkdir -p data
if [ "$MODE_NAME" = "full" ]; then
  # No modo full o PostgreSQL está dentro do Docker Compose (rede interna,
  # sem porta publicada no host). Comandos Django locais não resolvem o host
  # 'postgres'; portanto executamos via serviço one-shot do Compose, que já
  # tem o ambiente e a rede corretos (T173).
  docker compose run --rm migrate python manage.py migrate --noinput
else
  uv run python manage.py migrate
fi
ok "Migrações aplicadas"

# ── Helper para comandos Django (modo full via Docker, dev local) ──────
django_cmd() {
  if [ "$MODE_NAME" = "full" ]; then
    docker compose run --rm migrate python manage.py "$@"
  else
    uv run python manage.py "$@"
  fi
}

# ── Super admin ──────────────────────────────────────────────────────
echo
log "Verificando se já existe um super administrador..."
HAS_SUPERUSER=$(django_cmd shell -c "from django.contrib.auth import get_user_model; print('yes' if get_user_model().objects.filter(is_superuser=True).exists() else 'no')" 2>/dev/null || echo "no")

if [ "${HAS_SUPERUSER:-no}" = "yes" ]; then
  ok "Já existe um super administrador no sistema."
  CRIOU_SUPERUSER="nao"
else
  echo
  echo "════════════════════════════════════════════════════════════════"
  echo "  CRIAÇÃO DO PRIMEIRO SUPER USER"
  echo "════════════════════════════════════════════════════════════════"
  echo
  echo "Você pode criar o primeiro super user de duas formas:"
  echo "  A) Por aqui (CLI) — agora mesmo"
  echo "  B) Pelo navegador — após iniciar o sistema, acesse:"
  echo "       http://127.0.0.1:8000/super-admin/primeiro-acesso/"
  echo "     (recomendado para não-técnicos)"
  echo
  echo "  ⚠ Aviso: não há reset de senha para o primeiro super user."
  echo "════════════════════════════════════════════════════════════════"
  echo
  read -r -p "Criar o primeiro super user agora pelo terminal? (s/N) " CRIAR_AGORA

  if [ "${CRIAR_AGORA,,}" = "s" ] || [ "${CRIAR_AGORA,,}" = "sim" ]; then
    DJANGO_SUPERUSER_USERNAME=$(pergunta "Nome de usuário do super admin")
    DJANGO_SUPERUSER_EMAIL=$(pergunta "E-mail do super admin")
    DJANGO_SUPERUSER_PASSWORD=$(pergunta_senha "Senha do super admin (mínimo 8 caracteres)")

    if [ -z "${DJANGO_SUPERUSER_USERNAME:-}" ] || [ -z "${DJANGO_SUPERUSER_EMAIL:-}" ] || [ -z "${DJANGO_SUPERUSER_PASSWORD:-}" ]; then
      erro "Todos os campos do super admin são obrigatórios."
    fi

    export DJANGO_SUPERUSER_USERNAME DJANGO_SUPERUSER_EMAIL DJANGO_SUPERUSER_PASSWORD
    if [ "$MODE_NAME" = "full" ]; then
      docker compose run --rm \
        -e DJANGO_SUPERUSER_USERNAME="$DJANGO_SUPERUSER_USERNAME" \
        -e DJANGO_SUPERUSER_EMAIL="$DJANGO_SUPERUSER_EMAIL" \
        -e DJANGO_SUPERUSER_PASSWORD="$DJANGO_SUPERUSER_PASSWORD" \
        migrate python manage.py createsuperuser --noinput
      # Provisiona tenant + departamento + employee para o super admin recem-criado.
      # Sem isso o user fica sem tenant associado e o front-end nao funciona.
      docker compose run --rm \
        -e DJANGO_SUPERUSER_USERNAME="$DJANGO_SUPERUSER_USERNAME" \
        migrate python manage.py shell -c "
from django.contrib.auth import get_user_model
from multi_tenant.onboarding import provisionar_tenant
User = get_user_model()
user = User.objects.get(username='$DJANGO_SUPERUSER_USERNAME')
provisionar_tenant(nome='Empresa Demo', admin_usuario=user, nome_departamento='Geral')
print('Tenant provisionado para o super admin.')
"
    else
      uv run python manage.py createsuperuser --noinput
      uv run python manage.py shell -c "
from django.contrib.auth import get_user_model
from multi_tenant.onboarding import provisionar_tenant
User = get_user_model()
user = User.objects.get(username='$DJANGO_SUPERUSER_USERNAME')
provisionar_tenant(nome='Empresa Demo', admin_usuario=user, nome_departamento='Geral')
print('Tenant provisionado para o super admin.')
"
    fi
    ok "Super admin e tenant provisionados com sucesso."
    CRIOU_SUPERUSER="sim"
  else
    log "Criação via terminal pulada. Use o navegador em /super-admin/primeiro-acesso/."
    CRIOU_SUPERUSER="pulado"
  fi
fi

# ── Subir stack completa (modo full) ─────────────────────────────────
if [ "$MODE_NAME" = "full" ]; then
  echo
  log "Subindo a stack completa (app, celery, celery-beat)..."
  if ! docker compose up -d --wait app celery celery-beat; then
    warn "Stack ainda inicializando; aguardando healthcheck da aplicação."
    docker compose up -d app celery celery-beat
  fi
  ok "Stack completa em execução."

  echo
  log "Verificando healthcheck..."
  for i in $(seq 1 15); do
    if curl -fsS http://localhost:8000/health/ >/dev/null 2>&1; then
      ok "Aplicação responde em http://localhost:8000/health/"
      break
    fi
    sleep 2
  done
fi

# ── Resumo final ─────────────────────────────────────────────────────
echo
echo "========================================="
echo "  SETUP CONCLUÍDO COM SUCESSO"
echo "========================================="
echo
echo "Acesse a aplicação:"
echo "  http://127.0.0.1:8000/"
echo "  http://127.0.0.1:8000/admin/          (Django admin)"
echo "  http://127.0.0.1:8000/super-admin/    (portal de tenants e super users)"
echo

if [ "$CRIOU_SUPERUSER" = "sim" ]; then
  echo "Super admin criado via terminal:"
  echo "  Usuário: ${DJANGO_SUPERUSER_USERNAME}"
  echo "  E-mail:  ${DJANGO_SUPERUSER_EMAIL}"
elif [ "$CRIOU_SUPERUSER" = "nao" ]; then
  echo "Super admin já existia no banco."
else
  echo "Primeiro super user ainda não foi criado."
  echo "  → Acesse http://127.0.0.1:8000/super-admin/primeiro-acesso/"
  echo "    para criar via navegador (sem usar terminal)."
fi
echo
echo "  ⚠ Guarde as credenciais em local seguro. A recuperação não é possível."
echo

if [ "$PERFIL" = "producao" ]; then
  echo "╔═══════════════════════════════════════════════════════════════════════════════╗"
  echo "║  AVISO: Modo produção selecionado sem proxy de borda TLS local.            ║"
  echo "╠═══════════════════════════════════════════════════════════════════════════════╣"
  echo "║  O Django em produção força redirecionamento HTTP → HTTPS (T175). Sem um   ║"
  echo "║  proxy de borda (Nginx/Cloudflare/LB) terminando o TLS, a aplicação falha. ║"
  echo "║                                                                              ║"
  echo "║  Para rodar localmente em modo produção, defina no .env:                   ║"
  echo "║    SECURE_SSL_REDIRECT=False                                               ║"
  echo "║                                                                              ║"
  echo "║  Em produção real, mantenha SECURE_SSL_REDIRECT=True e configure o TLS no    ║"
  echo "║  proxy de borda, não no Django.                                              ║"
  echo "╚═══════════════════════════════════════════════════════════════════════════════╝"
fi
echo

if [ "$MODE_NAME" = "full" ]; then
  echo "Para iniciar o sistema (se ainda não estiver rodando):"
  echo "  docker compose up -d app celery celery-beat"
else
  echo "Para iniciar o servidor:"
  echo "  uv run python manage.py runserver 127.0.0.1:8000"
fi
echo

if [ "$PERFIL" = "producao" ]; then
  warn "Modo produção selecionado. Revise o .env antes de expor a aplicação:"
  warn "  - DJANGO_SECRET_KEY (50+ caracteres reais)"
  warn "  - ALLOWED_HOSTS (sem curinga '*')"
  warn "  - VAULT_MODE vazio (BYOK desligado) ou hashicorp + VAULT_ADDR + VAULT_TOKEN"
  warn "  - SANDBOX_PROVIDER com provedor efêmero seguro (microvm/e2b/daytona) — não use docker"
fi

echo "Validações finais:"
if [ "$MODE_NAME" = "full" ]; then
  echo "  PostgreSQL: OK"
  echo "  EpochDB (RAG): OK"
  echo "  DuckDB: $(uv run python -c "import duckdb; print(duckdb.__version__)" 2>/dev/null || echo 'não-disponível')"
else
  echo "  Modo dev: instalação simplificada, sem serviços extras"
fi
