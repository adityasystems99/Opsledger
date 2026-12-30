# Build context: apps/api. Adds the embedding stack to the real API environment.
FROM opsledger-api
USER root
RUN uv pip install --python /srv/.venv/bin/python fastembed
ENV HF_HOME=/models FASTEMBED_CACHE_PATH=/models
RUN /srv/.venv/bin/python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5')"
RUN chmod -R a+rX /models
USER opsledger
ENV HF_HUB_OFFLINE=1
ENTRYPOINT ["/srv/.venv/bin/python", "-"]
