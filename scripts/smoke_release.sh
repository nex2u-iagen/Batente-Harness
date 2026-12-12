#!/usr/bin/env bash
# Smoke de release: build -> migrations -> health -> epochdb -> chat (T194/T061).
#
# Prove que o artefato de produção funciona fora do pytest: a mesma imagem
# do deploy, o mesmo Compose, `migrate` como serviço one-shot, gunicorn
# servindo, o EpochDB (banco único do RAG) respondendo na rede interna e o
# caminho do chat exercitado de ponta a ponta (HTTP + sessão
# criada no banco), sem depender de chave de LLM.
#
# Uso:
#   scripts/smoke_release.sh                    # build + tudo
#   scripts/smoke_release.sh --skip-build       # reaproveita a imagem
#   scripts/smoke_release.sh --keep-up          # deixa os containers no ar
#   scripts/smoke_release.sh --skip-chat        # só build/migrations/health
#   scripts/smoke_release.sh --timeout 180      # espera do health (segundos)
#
# Requisitos: docker com compose v2, `.env` válido (produção) e porta 8000 livre.
# Não é gate do CI de PR (build de imagem é lento): é o smoke de release.

set -euo pipefail

RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

BASE_URL="http://127.0.0.1:8000"
SMOKE_USER="smoke_release"
SMOKE_SENHA="smoke-nao-e-producao-123"
SKIP_BUILD=0
KEEP_UP=0
SKIP_CHAT=0
TIMEOUT=120
PASSOS=()
FALHAS=()

while [[ $# -gt 0 ]]; do
    case "$1" in
        --skip-build) SKIP_BUILD=1; shift ;;
        --keep-up) KEEP_UP=1; shift ;;
        --skip-chat) SKIP_CHAT=1; shift ;;
        --timeout) TIMEOUT="$2"; shift 2 ;;
        -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
        *) echo "opção desconhecida: $1" >&2; exit 2 ;;
    esac
done

log()  { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
ok()   { printf '  \033[32mOK\033[0m  %s\n' "$*"; PASSOS+=("$*"); }
falha() { printf '  \033[31mFALHA\033[0m  %s\n' "$*" >&2; FALHAS+=("$*"); }

cleanup() {
    if [[ $KEEP_UP -eq 1 ]]; then
        echo "(--keep-up: containers no ar; derrube com 'docker compose down')"
        return
    fi
    log " Derrubando app (postgres e volumes preservados)"
    docker compose stop app >/dev/null 2>&1 || true
}
trap cleanup EXIT

# ── 1. Preflight ────────────────────────────────────────────────────────
log "1/6 Preflight"
command -v docker >/dev/null || { falha "docker ausente"; exit 1; }
docker compose version >/dev/null || { falha "docker compose v2 ausente"; exit 1; }
[[ -f .env ]] || { falha ".env ausente (cp .env.example .env e ajuste para produção)"; exit 1; }

# Credenciais do AMBIENTE (o Compose lê .env, mas o shell não): sem isso o
# check de drift compararia contra o default e acusaria falso positivo.
valor_do_env() { grep -m1 "^$1=" .env | cut -d= -f2- ; }
POSTGRES_USER="$(valor_do_env POSTGRES_USER)"
POSTGRES_PASSWORD="$(valor_do_env POSTGRES_PASSWORD)"
POSTGRES_DB_NAME="$(valor_do_env POSTGRES_DB)"

# A guarda de produção (T175) recusa configuração de exemplo; falhar aqui
# com a mensagem certa é melhor que ver o container morrer no boot.
grep -q '^DJANGO_SECRET_KEY=troque-por-uma-chave-secreta-forte$' .env \
    && { falha "DJANGO_SECRET_KEY ainda é o placeholder do .env.example (T175)"; exit 1; }
grep -q '^POSTGRES_PASSWORD=harness$' .env \
    && { falha "POSTGRES_PASSWORD ainda é a senha de exemplo (o guard T175 recusa)"; exit 1; }
ok "docker, compose e .env de produção presentes"

# ── 2. Build ───────────────────────────────────────────────────────────
if [[ $SKIP_BUILD -eq 1 ]]; then
    log "2/6 Build (pulado)"
    ok "build pulado (--skip-build)"
else
    log "2/6 Build da imagem de produção"
    if docker compose build app; then
        ok "imagem construída (harness-base-pme:$(valor_do_env HARNESS_VERSION))"
    else
        falha "docker compose build app"
        exit 1
    fi
fi

# ── 3. Banco ───────────────────────────────────────────────────────────
log "3/6 Banco de dados (postgres + healthcheck)"
docker compose up -d postgres >/dev/null
for _ in $(seq 1 30); do
    estado=$(docker inspect --format '{{.State.Health.Status}}' "$(docker compose ps -q postgres)" 2>/dev/null || echo starting)
    [[ "$estado" == "healthy" ]] && break
    sleep 2
done
[[ "$estado" == "healthy" ]] || { falha "postgres não ficou healthy"; exit 1; }
ok "postgres healthy"

# Drift de credencial: o volume do Postgres guarda a senha do PRIMEIRO start.
# Trocar POSTGRES_PASSWORD no .env não migra a role -> falha de autenticação
# mais adiante, com mensagem que não aponta a causa. Detectamos aqui.
if ! docker compose exec -T -e PGPASSWORD="$POSTGRES_PASSWORD" postgres \
        psql -U "$POSTGRES_USER" -d "$POSTGRES_DB_NAME" -At -c "SELECT 1" >/dev/null 2>&1; then
    falha "senha do Postgres não confere com POSTGRES_PASSWORD do .env (volume antigo)"
    cat >&2 <<'AVISO'
  O volume do Postgres guarda a senha do primeiro start: trocar a variável no
  .env não altera a role. Duas saídas:

    a) alinhar sem perder dados (recomendado):
       docker compose exec -T -e PGPASSWORD=<senha-antiga> postgres \
         psql -U harness -d postgres -c "ALTER ROLE harness WITH PASSWORD='<nova>';"

    b) recriar o banco (DESTRUITIVO, ambiente descartável):
       docker compose down -v
AVISO
    exit 1
fi
ok "credencial do Postgres confere com o .env"

# ── 4. Migrations ──────────────────────────────────────────────────────
log "4/6 Janela de migrations (serviço one-shot)"
# Sinal de falha = exit code != 0 OU traceback real do Python. Procurar a
# palavra "error" solta no output dava falso positivo (warnings de migrations).
if saida_migrate=$(docker compose run --rm -T migrate 2>&1); then
    if grep -q "Traceback (most recent call last)" <<<"$saida_migrate"; then
        falha "migrate produziu traceback: $(tail -3 <<<"$saida_migrate" | tr '\n' ' ')"
        exit 1
    fi
    resumo_mig=$(grep -oE 'Applying [a-z_]+\.[0-9]+|No migrations to apply' <<<"$saida_migrate" | tail -1)
    ok "migrate aplicado (${resumo_mig:-sem migrations novas})"
else
    falha "migrate falhou (exit != 0): $(tail -3 <<<"$saida_migrate" | tr '\n' ' ')"
    exit 1
fi

# ── 5. App no ar ───────────────────────────────────────────────────────
log "5/6 Subindo a aplicação e esperando o healthcheck"
docker compose up -d app >/dev/null
saude=0
for _ in $(seq 1 "$((TIMEOUT / 3))"); do
    if curl -fsS "${BASE_URL}/health/" >/dev/null 2>&1; then saude=1; break; fi
    sleep 3
done
if [[ $saude -eq 0 ]]; then
    falha "/health/ não respondeu 200 em ${TIMEOUT}s"
    docker compose logs --tail=30 app >&2 || true
    exit 1
fi
ok "healthcheck respondeu 200"

saude_corpo=$(curl -fsS "${BASE_URL}/health/")
if grep -qE '"status": ?"ok"' <<<"$saude_corpo"; then
    ok "payload do health: $saude_corpo"
else
    falha "payload do health inesperado: $saude_corpo"
    exit 1
fi

# O app é acessado por trás de um proxy TLS (SECURE_PROXY_SSL_HEADER/T175):
# em produção, sem o header, tudo vira 301 para https. O smoke fala como o
# proxy falaria, que é o caminho real do deploy.
H_PROXY=(-H "X-Forwarded-Proto: https")
[[ "${SECURE_SSL_REDIRECT:-sim}" == "nao" ]] && H_PROXY=()

codigo_login=$(curl -o /dev/null -s "${H_PROXY[@]}" -w '%{http_code}' "${BASE_URL}/login/")
[[ "$codigo_login" == "200" ]] && ok "/login/ respondeu 200" || { falha "/login/ respondeu $codigo_login"; exit 1; }

# Estáticos servidos pelo WhiteNoise (T172): sem isso o produto abre sem CSS.
codigo_css=$(curl -o /dev/null -s "${H_PROXY[@]}" -w '%{http_code}' "${BASE_URL}/static/css/base.css")
[[ "$codigo_css" == "200" ]] && ok "estático /static/css/base.css respondeu 200" \
    || { falha "estático respondeu $codigo_css (WhiteNoise/collectstatic)"; exit 1; }

# Chat sem sessão deve redirecionar para o login (não 500 nem 200).
redirect=$(curl -o /dev/null -s "${H_PROXY[@]}" -w '%{http_code} %{redirect_url}' "${BASE_URL}/chat/")
[[ "$redirect" == 302* ]] && ok "/chat/ sem sessão -> $redirect" \
    || { falha "/chat/ sem sessão respondeu '$redirect' (esperado 302)"; exit 1; }

# ── 5b. EpochDB no ar (T061) ──────────────────────────────────────────
# Banco único do RAG: o serviço `epochdb` (mesma imagem, rede `backend`
# interna) precisa estar healthy e responder `GET /health` de dentro do
# próprio container. Sem isso, o chat com RAG habilitado degrada para
# "indisponível" em vez de recuperar contexto.
log "5b/6 EpochDB (banco único do RAG) na rede interna"
docker compose up -d epochdb >/dev/null
saude_epoch=0
for _ in $(seq 1 "$((TIMEOUT / 3))"); do
    estado_epoch=$(docker inspect --format '{{.State.Health.Status}}' "$(docker compose ps -q epochdb)" 2>/dev/null || echo starting)
    [[ "$estado_epoch" == "healthy" ]] && { saude_epoch=1; break; }
    sleep 3
done
[[ "$saude_epoch" -eq 1 ]] || { falha "epochdb não ficou healthy em ${TIMEOUT}s"; exit 1; }
ok "epochdb healthy (start_period 60s, rede backend)"

if docker compose exec -T epochdb curl -fsS http://localhost:8001/health | grep -qE '"status": ?"ok"'; then
    ok "epochdb GET /health -> status ok (dentro do container)"
else
    falha "epochdb GET /health sem status ok"
    exit 1
fi

# Ping da app ao EpochDB pelo EPOCHDB_URL (o caminho real do RAG remoto):
# prova que a rede `backend` interna resolve e alcança o serviço.
if docker compose exec -T app python -c "
import os, urllib.request, json
url = os.environ.get('EPOCHDB_URL', 'http://epochdb:8001').rstrip('/') + '/health'
carga = json.load(urllib.request.urlopen(url, timeout=10))
assert carga.get('status') == 'ok', carga
print('epochdb via EPOCHDB_URL:', url)
" 2>&1 | grep -q "epochdb via EPOCHDB_URL"; then
    ok "app alcança o EpochDB via EPOCHDB_URL (/health ok)"
else
    falha "app não alcança o EpochDB via EPOCHDB_URL"
    exit 1
fi

# ── 6. Chat autenticado ────────────────────────────────────────────────
if [[ $SKIP_CHAT -eq 1 ]]; then
    log "6/6 Chat autenticado (pulado)"
    ok "chat pulado (--skip-chat)"
else
    log "6/6 Chat autenticado (cria tenant, sessão e lê o polling)"
    # Cria o superusuário de smoke e garante tenant associado
    docker compose exec -T app python manage.py shell -c "
import os
from django.contrib.auth.models import User
from multi_tenant.models import Tenant, Department, Employee

username = '$SMOKE_USER'
senha = '$SMOKE_SENHA'

u = User.objects.filter(username=username).first()
if not u:
    u = User.objects.create_superuser(username, f'{username}@smoke.local', senha)
else:
    u.set_password(senha)
    u.save()

# Garante tenant + employee para o usuário
t = Tenant.objects.filter(name='Empresa Smoke').first()
if t is None:
    t = Tenant.objects.create(name='Empresa Smoke', slug='empresa-smoke')
depto = Department.objects.filter(tenant=t).first()
if depto is None:
    depto = Department.objects.create(nome='Departamento Smoke', tenant=t)
emp, _ = Employee.objects.get_or_create(user=u, defaults={'tenant': t, 'departamento': depto})
print('USUARIO_PRONTO:', u.username, 'tenant_id=', t.id)
" >/dev/null 2>&1

    jar=$(mktemp)
    token_csrf=$(curl -s "${H_PROXY[@]}" -c "$jar" "${BASE_URL}/login/" \
        | grep -oP 'name="csrfmiddlewaretoken" value="\K[^"]+' | head -1)
    if [[ -z "$token_csrf" ]]; then
        falha "csrfmiddlewaretoken não encontrado no formulário de login"
        rm -f "$jar"; exit 1
    fi
    if curl -s -o /dev/null -b "$jar" -c "$jar" -e "${BASE_URL}/login/" \
        -d "csrfmiddlewaretoken=${token_csrf}&username=${SMOKE_USER}&password=${SMOKE_SENHA}" \
        -w '%{http_code}' "${BASE_URL}/login/" | grep -q "^302$"; then
        ok "login do superusuário de smoke"
    else
        falha "login do superusuário de smoke falhou"
        rm -f "$jar"; exit 1
    fi

    token_csrf=$(curl -s "${H_PROXY[@]}" -b "$jar" -c "$jar" "${BASE_URL}/chat/" \
        | grep -oP 'name="csrfmiddlewaretoken" value="\K[^"]+' | head -1)
    agente_id=$(docker compose exec -T app python manage.py shell -c "
from agente_runtime.models import AgentTemplate
print(AgentTemplate.objects.filter(life_status__in=['PRONTO','ATIVO']).values_list('id', flat=True).first() or '')
" 2>/dev/null | tail -1 | tr -d '[:space:]')

    if [[ -z "$agente_id" ]]; then
        falha "nenhum agente PRONTO/ATIVO no tenant de smoke (crie um ou rode com --skip-chat)"
        rm -f "$jar"; exit 1
    fi

    destino=$(curl -s "${H_PROXY[@]}" -o /dev/null -b "$jar" -c "$jar" -e "${BASE_URL}/chat/" \
        -d "csrfmiddlewaretoken=${token_csrf}&agente_id=${agente_id}&mensagem=smoke%20release" \
        -w '%{http_code} %{redirect_url}' "${BASE_URL}/chat/nova/")
    sessao_id=$(grep -oE '[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}' <<<"$destino" | head -1)
    if [[ "$destino" == 302* && -n "$sessao_id" ]]; then
        ok "sessão criada via /chat/nova/ -> $sessao_id"
    else
        falha "criação de sessão via /chat/nova/ respondeu '$destino'"
        rm -f "$jar"; exit 1
    fi

    polling=$(curl -s "${H_PROXY[@]}" -b "$jar" "${BASE_URL}/chat/${sessao_id}/ajax/")
    status_poll=$(grep -oE '"status": ?"[A-Z_]+"' <<<"$polling" | head -1 | grep -oE '[A-Z_]+"$' | tr -d '"')
    if [[ -n "$status_poll" ]]; then
        ok "polling JSON respondeu status=$status_poll"
    else
        falha "polling /ajax/ sem status: $polling"
        rm -f "$jar"; exit 1
    fi
    rm -f "$jar"
fi

# ── Resumo ─────────────────────────────────────────────────────────────
log "Resumo do smoke de release"
printf '  passos ok: %d\n' "${#PASSOS[@]}"
for passo in "${PASSOS[@]}"; do printf '    - %s\n' "$passo"; done
if [[ ${#FALHAS[@]} -gt 0 ]]; then
    printf '  falhas: %d\n' "${#FALHAS[@]}" >&2
    for passo in "${FALHAS[@]}"; do printf '    - %s\n' "$passo" >&2; done
    exit 1
fi
printf '\n\033[32mSMOKE DE RELEASE OK\033[0m\n'
