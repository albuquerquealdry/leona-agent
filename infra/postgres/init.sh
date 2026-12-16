#!/bin/sh
# Roda só na primeira inicialização do volume: um banco para cada serviço.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<SQL
CREATE DATABASE langfuse;
CREATE DATABASE litellm;
SQL
