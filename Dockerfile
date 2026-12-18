FROM node:24.24.0-bookworm-slim@sha256:115c0283a4266dd3efe6c0cd3841738842d8fd66fb8b4fd2eebbaee2ff7d27b8 AS assets
WORKDIR /build
COPY package*.json ./
RUN npm ci --ignore-scripts --no-audit --no-fund
COPY docs/evidence/lucide-react-1.91.0-LICENSE.txt docs/evidence/
COPY web/ web/
COPY public/ public/
COPY index.html tsconfig.json ./
COPY scripts/shell.mjs scripts/shell.mjs
RUN npm run build

FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7 AS python
WORKDIR /app
COPY requirements.lock .
RUN python -m venv /opt/daybook && /opt/daybook/bin/pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock && /opt/daybook/bin/pip check
COPY scripts/go.mod scripts/go.sum scripts/runtime.json scripts/build_age.py ./
RUN python build_age.py /opt/daybook/bin

FROM python:3.13.18-slim-trixie@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ENV PATH="/opt/daybook/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 DATA_ROOT=/state
WORKDIR /app
COPY scripts/runtime.json scripts/runtime_updates.py ./
RUN python runtime_updates.py
COPY --from=python /opt/daybook /opt/daybook
COPY --from=assets /build/dist /app/dist
COPY api/ api/
COPY migrations/ migrations/
COPY THIRD_PARTY_LICENSES.md .
COPY docs/evidence/lucide-react-1.91.0-LICENSE.txt docs/evidence/
COPY docs/notices/ docs/notices/
RUN mkdir /state && chmod 700 /state && chown 10001:10001 /state
USER 10001:10001
ENTRYPOINT ["python","-m","api.operator"]
CMD ["verify"]
