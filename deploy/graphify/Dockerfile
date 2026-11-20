# Graphify CLI (https://github.com/Graphify-Labs/graphify), PyPI "graphifyy".
# Code graphs are built locally with tree-sitter — no LLM, no network.
# Build: docker build --network host -t graphify-runtime:0.9.113 .
#        (this host's Docker bridge has no DNS)
FROM python:3.13-slim
ARG GRAPHIFY_VERSION=0.9.113
RUN pip install --no-cache-dir "graphifyy[mcp,leiden,sql]==${GRAPHIFY_VERSION}" \
 && graphify --version
COPY sitecustomize.py /usr/local/lib/python3.13/site-packages/sitecustomize.py
# code-only by default: never send docs/PDFs to an LLM unless a run opts in
ENV GRAPHIFY_BACKEND=none GRAPHIFY_QUERY_LOG_DISABLE=1
ENTRYPOINT ["graphify"]
