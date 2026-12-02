ARG POSTGRES_VERSION=17-alpine
FROM postgres:${POSTGRES_VERSION}

RUN apk add --no-cache restic ca-certificates

COPY backup.sh prune.sh check.sh /usr/local/bin/
RUN chmod +x /usr/local/bin/backup.sh /usr/local/bin/prune.sh /usr/local/bin/check.sh

ENV RESTIC_CACHE_DIR=/cache
