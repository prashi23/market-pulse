-- Streaming job: raw ticks from Kafka -> 1-minute OHLCV bars in an Iceberg table.
-- Event-time windows with a 5s watermark, so late ticks still land in the right minute.

SET 'execution.runtime-mode' = 'streaming';
SET 'pipeline.name' = 'ticks-to-bars-1m';

CREATE CATALOG lake WITH (
  'type' = 'iceberg',
  'catalog-type' = 'rest',
  'uri' = 'http://iceberg-rest:8181',
  'warehouse' = 's3://warehouse/',
  'io-impl' = 'org.apache.iceberg.aws.s3.S3FileIO',
  's3.endpoint' = 'http://minio:9000',
  's3.path-style-access' = 'true'
);

CREATE DATABASE IF NOT EXISTS lake.market;

CREATE TABLE IF NOT EXISTS lake.market.bars_1m (
  symbol        STRING,
  window_start  TIMESTAMP(3),
  `open`        DOUBLE,
  high          DOUBLE,
  low           DOUBLE,
  `close`       DOUBLE,
  volume        BIGINT,
  trades        BIGINT
) PARTITIONED BY (symbol) WITH (
  'format-version' = '2',
  'write.upsert.enabled' = 'false'
);

CREATE TEMPORARY TABLE ticks (
  symbol  STRING,
  price   DOUBLE,
  size    BIGINT,
  ts_ms   BIGINT,
  ts AS TO_TIMESTAMP_LTZ(ts_ms, 3),
  WATERMARK FOR ts AS ts - INTERVAL '5' SECOND
) WITH (
  'connector' = 'kafka',
  'topic' = 'ticks',
  'properties.bootstrap.servers' = 'kafka:9092',
  'properties.group.id' = 'flink-bars',
  'scan.startup.mode' = 'group-offsets',
  'properties.auto.offset.reset' = 'earliest',
  'format' = 'json'
);

INSERT INTO lake.market.bars_1m
SELECT
  symbol,
  CAST(window_start AS TIMESTAMP(3)),
  FIRST_VALUE(price),
  MAX(price),
  MIN(price),
  LAST_VALUE(price),
  SUM(size),
  COUNT(*)
FROM TABLE(TUMBLE(TABLE ticks, DESCRIPTOR(ts), INTERVAL '1' MINUTE))
GROUP BY symbol, window_start, window_end;
