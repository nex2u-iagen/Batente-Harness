# Passo 3 — Iniciar a aplicação

Agora a instalação foi concluída e o super administrador foi criado ou será criado no processo de setup.

## Modo dev (SQLite local)

```bash
cd <caminho-do-projeto>
uv run python manage.py runserver 127.0.0.1:8000
```

## Modo full (Docker Compose)

Se você usou o `scripts/setup_leigo.sh 2`, a stack já deve estar no ar. Para conferir ou subir:

```bash
docker compose up -d app celery celery-beat
curl -fsS http://127.0.0.1:8000/health/
```

A aplicação ficará disponível em:

- http://127.0.0.1:8000/
- http://127.0.0.1:8000/admin/
- http://127.0.0.1:8000/health/ (healthcheck)

## Fazer login

Use as credenciais do super admin que você registrou e guardou.

> Importante: essa conta é a porta de entrada administrativa. Não perca a senha.
> Não existe recuperação automática no fluxo inicial.

## Checklist final

- [ ] Python 3.13+ instalado
- [ ] `uv` instalado
- [ ] `.env` criado
- [ ] migrações aplicadas
- [ ] PostgreSQL validado se o modo full foi usado
- [ ] EpochDB validado se o modo full foi usado
- [ ] usuário admin registrado e guardado em local seguro
- [ ] servidor iniciado
- [ ] aplicação acessível no navegador

## Aplicação pronta

Se todos os itens acima estiverem concluídos, a aplicação está pronta para iniciar.

## Modo dev vs full

- Modo dev: mais simples e rápido, foco em uso local e teste inicial
- Modo full: infraestrutura completa para PostgreSQL, EpochDB e analítica avançada

## Se quiser continuar com infraestrutura completa

Use o Docker Compose do projeto para subir os serviços e ajustar o `.env` conforme necessário.
