# Agent Visibility Engine

Captura local de probes com OpenAI ou Gemini e evidências auditáveis em PostgreSQL.

O limite público do produto é o serviço Java/Spring. A Analysis API Python é
um serviço interno autenticado por token, acessado pelo Java; o Next.js não
acessa Python diretamente.

```text
/
├── capture/       # Serviço Java 21 / Spring Boot, Maven e Dockerfile
├── analysis/      # Normalização Python, persistência versionada e Dockerfile
├── contracts/     # OpenAPI, coleções Postman e fixtures compartilhadas
├── infra/         # Docker Compose e scripts de execução
└── docs/          # Operação, arquitetura e configuração dos providers
```

O `pom.xml` da raiz agrega `capture/`; o Maven Wrapper permanece na raiz. Abra esse `pom.xml` no IntelliJ e execute **Reload All Maven Projects** após a reorganização. Use JDK 21 e o módulo `capture` na configuração `CaptureApplication`.

## Iniciar no Windows

Execute os comandos na raiz do repositório. Se ainda não tiver `.env`, copie `.env.example` e configure localmente a chave do provider escolhido.

```powershell
docker compose --env-file .env -f infra/docker-compose.yml up -d --wait postgres
.\infra\scripts\run-local.ps1 -JavaHome 'C:\Users\User\.jdks\graalvm-jdk-21.0.7'
```

API: `http://127.0.0.1:8085`. Banco: `127.0.0.1:5435`. O Compose mantém o nome de projeto `agenticsearchengine` e o volume `postgres_data`, preservando a identidade do banco anterior.

No IntelliJ, configure `OPENAI_API_KEY` ou `GEMINI_API_KEY` em **Run → Edit Configurations → CaptureApplication → Environment variables** e reinicie a aplicação. O arquivo `.env` só é carregado pelo script acima ou por uma configuração explícita da IDE.

## Testar e empacotar

```powershell
$env:JAVA_HOME = 'C:\Users\User\.jdks\graalvm-jdk-21.0.7'
.\mvnw.cmd verify
# Executar diretamente o módulo Java
.\mvnw.cmd -pl capture spring-boot:run
```

A suíte usa PostgreSQL real via Testcontainers e providers HTTP simulados; não faz chamadas pagas. O JAR fica em `capture/target/capture-0.1.0.jar`. O contrato `contracts/openapi.yaml` é incorporado ao JAR em `/openapi.yaml` pelo Maven, sem cópia manual.

Importe `contracts/postman-gemini-collection.json` para Gemini ou `contracts/postman-collection.json` para escolher o provider. Para Gemini, defina `model`, `credentialProfileId=gemini`, `webSearch=OFF` ou `AUTO` e `runProbes=true`. A coleção deve rodar inteira pelo Runner. Uso real pode gerar cobrança; `REQUIRED` não é suportado pelo adapter Gemini.

## Containers

```powershell
# Capture em container: libere a porta 8085 se estiver executando pela IDE
docker compose --env-file .env -f infra/docker-compose.yml --profile app up -d --build
# Construir somente a imagem da Analysis API
docker build -f analysis/Dockerfile -t agent-visibility-analysis .
# Subir PostgreSQL, migration one-shot, Analysis API e worker interno
docker compose --env-file .env -f infra/docker-compose.yml `
  --profile analysis up -d --build --wait
```

Os dois Dockerfiles usam a raiz do repositório como contexto de build. A
Analysis API fica em `http://127.0.0.1:8090` apenas para smoke tests locais;
dentro do Compose, o Java acessa `http://analysis-api:8090` com
`ANALYSIS_INTERNAL_TOKEN`. Migrations e grants são executados pelo serviço
one-shot `analysis-migrate`, nunca durante o startup da API. A API Python não
tem autenticação de usuário, tenancy ou CORS: esses limites pertencem ao Java;
o token compartilhado protege somente a fronteira entre serviços. Veja
[docs/analysis-api.md](docs/analysis-api.md)
para o contrato interno completo e
[docs/analysis-api-deployment.md](docs/analysis-api-deployment.md) para o guia
operacional.

## Base Python

```powershell
python -m venv analysis/.venv
.\analysis\.venv\Scripts\python.exe -m pip install -e ./analysis
```

Para instalar usando `requirements.txt`, execute dentro de `analysis/` (`python -m pip install -r requirements.txt`), pois ele referencia o pacote local com `-e .`.

Para aplicar apenas as migrations do schema `analysis`, configure `ANALYSIS_DATABASE_URL` e execute:

```powershell
& .\analysis\.venv\Scripts\alembic.exe -c analysis\alembic.ini upgrade head
```

O runtime Python lê as tabelas históricas do Capture e grava somente em
`analysis.*`; as permissões mínimas estão em
[analysis/sql/permissions.sql](analysis/sql/permissions.sql). O serviço não
altera as tabelas do Capture.

## Desligar

Pare a aplicação Java e execute:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml --profile app down
```

O volume do banco é preservado. A documentação detalhada está em [docs/capture.md](docs/capture.md).
