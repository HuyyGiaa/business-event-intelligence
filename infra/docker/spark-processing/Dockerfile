FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM apache/spark:3.5.10-scala2.12-java17-python3-ubuntu

USER root

COPY --from=uv /uv /uvx /bin/

WORKDIR /opt/se363

COPY infra/docker/spark-processing/pyproject.toml infra/docker/spark-processing/uv.lock /opt/se363/runtime/
RUN uv sync --project /opt/se363/runtime --locked --no-dev --no-install-package pyspark

COPY infra/docker/spark-processing/warm_jars.py /opt/se363/runtime/warm_jars.py
RUN mkdir -p /opt/spark/ivy /data/bronze /data/silver /data/state /data/checkpoints \
    && /opt/spark/bin/spark-submit \
       --master local[1] \
       --packages io.delta:delta-spark_2.12:3.3.2,org.apache.spark:spark-sql-kafka-0-10_2.12:3.5.10,org.apache.hadoop:hadoop-aws:3.3.4 \
       --conf spark.jars.ivy=/opt/spark/ivy \
       /opt/se363/runtime/warm_jars.py \
    && chown -R spark:spark \
       /opt/se363 /opt/spark/ivy /data/bronze /data/silver /data/state /data/checkpoints

COPY --chown=spark:spark src /opt/se363/src
COPY --chown=spark:spark contracts /opt/se363/contracts

ENV PATH="/opt/se363/runtime/.venv/bin:${PATH}" \
    PYTHONPATH=/opt/se363/src \
    PYSPARK_PYTHON=/opt/se363/runtime/.venv/bin/python \
    PYSPARK_DRIVER_PYTHON=/opt/se363/runtime/.venv/bin/python \
    TZ=UTC

USER spark

ENTRYPOINT ["/opt/spark/bin/spark-submit"]
