# Consultation wallet API

A Django REST API for prepaid, per-minute consultations in INR. Customers fund a wallet through a mock recharge, choose a provider, and pay for completed consultation minutes.

## Run locally

Install Docker with Compose v2. From the repository root, copy `.env.example` to `.env` and fill in `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, `RECHARGE_CALLBACK_KEY`, and `BILLING_TRIGGER_KEY` with separate random values. Run the following command once per value if you need a generator. Use `Copy-Item .env.example .env` on PowerShell.

```sh
cp .env.example .env
docker run --rm python:3.12-slim python -c 'import secrets; print(secrets.token_hex(32))'
```

```sh
docker compose build
docker compose run --rm app python manage.py migrate
docker compose up -d app
docker compose exec app python manage.py create_provider demo-provider
```

The provider command prompts for a password and prints the provider ID. The API is available at `http://localhost:8000/api/v1/`. Swagger UI is at [API docs](http://localhost:8000/api/v1/docs/) and the OpenAPI schema is at [schema](http://localhost:8000/api/v1/schema/). Compose binds the Django development server to localhost.

Run the following command periodically, for example once a minute from a local scheduler. It settles each active session in a separate transaction. The protected HTTP billing endpoint can also settle an individual session.

```sh
docker compose exec -T app python manage.py bill_sessions
```

## Tests and checks

```sh
docker compose run --rm app pytest -q
docker compose run --rm app ruff check .
docker compose run --rm app ruff format --check .
docker compose run --rm app python manage.py check
docker compose run --rm app python manage.py makemigrations --check --dry-run
docker compose run --rm app python manage.py spectacular --validate --fail-on-warn --file /tmp/schema.yaml
```

Pytest creates a separate PostgreSQL test database. The Compose database role has permission to create it. For native development, use Python 3.12, install `requirements.txt` in a virtual environment, export the variables from `.env.example` with your own values, and use a PostgreSQL role with database creation permission for tests. Django reads exported variables directly. If the schema or code changes, rebuild the Compose application image before following the commands above.

## Example API workflow

These examples use a POSIX shell. Replace token, reference, session, provider ID, and key placeholders with values from preceding responses or your `.env`. Money is sent as a decimal string.

```sh
API=http://localhost:8000/api/v1

curl -fsS "$API/auth/register/" -H 'Content-Type: application/json' \
  -d '{"username":"demo-customer","password":"Demo-customer-strong-739!"}'

curl -fsS "$API/auth/token/" -H 'Content-Type: application/json' \
  -d '{"username":"demo-customer","password":"Demo-customer-strong-739!"}'
# Obtain the provider token from the same endpoint using the provisioned credentials.
USER_TOKEN='<customer access token>'
PROVIDER_TOKEN='<provider access token>'
RECHARGE_KEY='<RECHARGE_CALLBACK_KEY>'
BILLING_KEY='<BILLING_TRIGGER_KEY>'

curl -fsS "$API/wallet/recharges/" -H "Authorization: Bearer $USER_TOKEN" \
  -H 'Content-Type: application/json' -d '{"amount":"250.00"}'
REFERENCE='<reference from recharge response>'
curl -fsS "$API/internal/recharge-callback/" -H "X-Recharge-Key: $RECHARGE_KEY" \
  -H 'Content-Type: application/json' -d "{\"reference\":\"$REFERENCE\",\"status\":\"SUCCESS\"}"
curl -fsS "$API/wallet/" -H "Authorization: Bearer $USER_TOKEN"

curl -fsS "$API/consultations/" -H "Authorization: Bearer $USER_TOKEN" \
  -H 'Content-Type: application/json' -d '{"rate_per_minute":"50.00"}'
SESSION_ID='<id from consultation response>'
PROVIDER_ID='<numeric provider ID printed by create_provider>'
curl -fsS "$API/consultations/$SESSION_ID/assign/" -H "Authorization: Bearer $USER_TOKEN" \
  -H 'Content-Type: application/json' -d "{\"provider_id\":$PROVIDER_ID}"
curl -fsS -X POST "$API/consultations/$SESSION_ID/accept/" -H "Authorization: Bearer $PROVIDER_TOKEN"
curl -fsS -X POST "$API/consultations/$SESSION_ID/start/" -H "Authorization: Bearer $USER_TOKEN"
curl -fsS "$API/consultations/$SESSION_ID/" -H "Authorization: Bearer $USER_TOKEN"

# Trigger after at least one full minute to observe a debit.
curl -fsS -X POST "$API/internal/consultations/$SESSION_ID/bill/" -H "X-Billing-Key: $BILLING_KEY"
curl -fsS -X POST "$API/consultations/$SESSION_ID/end/" -H "Authorization: Bearer $USER_TOKEN"
```

To refresh an expired access token, POST `{"refresh":"<refresh token>"}` to `/api/v1/auth/token/refresh/` as JSON. A callback takes a reference and a terminal outcome. Repeating the same outcome succeeds with the same final status. A conflicting outcome returns HTTP 409. Invalid session transitions return HTTP 400 with an error code and detail.

## Session states

```mermaid
stateDiagram-v2
    [*] --> UNASSIGNED
    UNASSIGNED --> ASSIGNED: Owner assigns provider
    ASSIGNED --> ACCEPTED_BY_PROVIDER: Assigned provider accepts
    ACCEPTED_BY_PROVIDER --> IN_PROGRESS: Owner starts with at least five minutes of funds
    IN_PROGRESS --> COMPLETED: Owner or assigned provider ends
    IN_PROGRESS --> COMPLETED: System ends for insufficient funds
```

## Data model

```mermaid
erDiagram
    USER ||--o| WALLET : owns
    USER ||--o{ RECHARGE_TRANSACTION : initiates
    USER ||--o{ CONSULTATION_SESSION : owns
    USER o|--o{ CONSULTATION_SESSION : provides
    USER o|--o{ CONSULTATION_SESSION : ends
    WALLET ||--o{ WALLET_TRANSACTION : records
    CONSULTATION_SESSION ||--o{ BILLING_RECORD : bills
    RECHARGE_TRANSACTION o|--o| WALLET_TRANSACTION : credits
    BILLING_RECORD o|--|| WALLET_TRANSACTION : debits
```

## Implementation decisions

- A full elapsed minute costs one rate unit. A partial minute is free. Manual end settles outstanding full minutes. A periodic tick also checks funding for the next minute and completes the session at the last funded boundary if funds are insufficient. A delayed tick can record an effective end earlier than the processing timestamp.
- The wallet balance and session totals are summaries updated atomically alongside the ledger and minute records. PostgreSQL constrains wallet balances, one in-progress session per owner, and one charge per session minute. Financial operations lock the recharge or session before the wallet.
- The consultation owner supplies the fixed rate and selects a provider for this assessment. An authoritative pricing source and a provider discovery workflow are outside the implemented API.
- A scheduler controls how soon the system observes exhausted funds. The recorded duration is derived from server timestamps. There is no media connection to measure or disconnect.
- Public registration creates USER accounts. Operators provision PROVIDER accounts. The mock callback and internal billing trigger use separate credentials and are disabled when their corresponding key is unset.

See the [design](docs/DESIGN.md) for the PDF traceability checklist and billing examples.

## AI assistance

OpenAI Codex read the supplied requirements, drafted the design for approval, generated the implementation, migrations, tests, and documentation, and ran the verification described in the handoff.
