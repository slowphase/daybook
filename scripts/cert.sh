#!/bin/sh
# Run only for the assigned local profile on an isolated runner.
set -eu
umask 077
case "${APP_ENV:-}" in dev) ip=127.0.0.1;; qa) ip=127.0.0.2;; *) exit 1;; esac
dir=${1:?fresh private output directory required}
mkdir -m 700 "$dir"
cd "$dir"
openssl req -new -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout ca.key -out ca.pem -days 5 -subj "/CN=Daybook disposable $APP_ENV" -addext subjectKeyIdentifier=hash -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign,cRLSign
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout leaf.key -out request.csr -subj "/CN=$ip"
printf 'authorityKeyIdentifier=keyid:always\nsubjectKeyIdentifier=hash\nbasicConstraints=critical,CA:FALSE\nsubjectAltName=IP:%s\nextendedKeyUsage=serverAuth\nkeyUsage=critical,digitalSignature\n' "$ip" > ext
openssl x509 -req -in request.csr -CA ca.pem -CAkey ca.key -CAcreateserial -out leaf.pem -days 3 -extfile ext
openssl verify -CAfile ca.pem -verify_ip "$ip" leaf.pem
