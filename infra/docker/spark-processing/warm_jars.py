"""Resolve pinned Spark, Delta and Hadoop S3A packages during image build."""

from pyspark.sql import SparkSession

spark = (
    SparkSession.builder.appName("se363-warm-jars")
    .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")
    .getOrCreate()
)
spark.stop()
