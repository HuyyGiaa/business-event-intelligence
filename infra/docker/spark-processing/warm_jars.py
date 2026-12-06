"""Resolve pinned Spark packages during image build."""

from pyspark.sql import SparkSession

spark = SparkSession.builder.appName("se363-warm-jars").getOrCreate()
spark.stop()
