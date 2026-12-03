FROM flink:1.20.0-scala_2.12-java17

# Connector versions must match the Flink minor version (1.20).
ARG MAVEN=https://repo1.maven.org/maven2
RUN cd /opt/flink/lib && \
    wget -q ${MAVEN}/org/apache/flink/flink-sql-connector-kafka/3.4.0-1.20/flink-sql-connector-kafka-3.4.0-1.20.jar && \
    wget -q ${MAVEN}/org/apache/iceberg/iceberg-flink-runtime-1.20/1.7.1/iceberg-flink-runtime-1.20-1.7.1.jar && \
    wget -q ${MAVEN}/org/apache/iceberg/iceberg-aws-bundle/1.7.1/iceberg-aws-bundle-1.7.1.jar && \
    wget -q ${MAVEN}/org/apache/flink/flink-shaded-hadoop-2-uber/2.8.3-10.0/flink-shaded-hadoop-2-uber-2.8.3-10.0.jar

COPY sql /opt/sql
