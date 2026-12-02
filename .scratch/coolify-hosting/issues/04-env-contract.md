# Lock the Coolify environment contract

Type: grilling
Status: open
Blocked by: 02

## Question

Which exact Coolify variable names and expressions fill `POSTGRES_PASSWORD`, `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, and `DJANGO_CSRF_TRUSTED_ORIGINS`, and how are `POSTGRES_USER`, `POSTGRES_DB`, `POSTGRES_PORT`, `POSTGRES_VERSION`, and restic repository credentials exposed? What are the override rules, and how are generated secrets kept stable?

## Decide

- Secret generation: `SERVICE_PASSWORD_64_*` vs `SERVICE_REALBASE64_64_*` for `DJANGO_SECRET_KEY`; one-token names.
- Host/origin derivation: `SERVICE_FQDN_NGINX` / `SERVICE_URL_NGINX` vs `COOLIFY_FQDN` / `COOLIFY_URL`; explicit override for multi-domain and known `SERVICE_URL_*` bugs. Ticket 02 left domain-change staleness unmeasured; include a rename-and-redeploy check here.
- Whether `DATABASE_URL` is constructed in compose or by the existing Django entrypoint.
- `POSTGRES_VERSION` default and how the backup sidecar tracks it.
- `DJANGO_SECURE_SSL_REDIRECT` for HTTPS vs HTTP test domains; secure cookies are already hard-coded in `production.py`.
- Restic env contract: `RESTIC_REPOSITORY`, `RESTIC_PASSWORD`, backend credentials; document S3, SFTP, and local values so the backend swaps without editing the compose.
- Which variables are acceptable to leave in the stack `.env` given Coolify injects all of them into every service.
