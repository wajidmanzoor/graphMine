# iPDB (purduedb/iPDb) for the paper's baselines: the prebuilt Linux CLI of a release, which has
# remote LLM support (ENABLE_PREDICT=1 ENABLE_LLM_API=1) but no local model backends. The
# published Dockerfile of iPDB builds ONNX support only, so it is not used.
#   docker build -t tento/ipdb:1.2.0 scripts/paper/ipdb
#   docker run -d --name tento-ipdb -v ~/lbug_data/paper_eval/ipdb:/data \
#     -v ~/lbug_data/paper_eval/export:/export:ro tento/ipdb:1.2.0
#   docker exec -i -e OPENAI_API_KEY tento-ipdb ipdb /data/<db> < query.sql
FROM debian:bookworm-slim
ARG IPDB_VERSION=v1.2.0
ARG TARGETARCH
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl unzip libstdc++6 libssl3 \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/ipdb
RUN curl -fsSLO "https://github.com/purduedb/iPDb/releases/download/${IPDB_VERSION}/ipdb-cli-linux-${TARGETARCH}.zip" \
 && unzip -q "ipdb-cli-linux-${TARGETARCH}.zip" && rm "ipdb-cli-linux-${TARGETARCH}.zip" \
 && bin="$(find /opt/ipdb -type f -name ipdb | head -1)" && chmod +x "$bin" \
 && ln -s "$bin" /usr/local/bin/ipdb && ls -la /opt/ipdb
WORKDIR /data
CMD ["sleep", "infinity"]
