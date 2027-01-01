# Benchmarks

<!-- github-only -->
> On GitHub the sections taken from the [README](../README.md) appear empty; the documentation site fills them in.
<!-- /github-only -->

## Results

<!-- include: ../README.md#how-it-compares -->

## Run it yourself

The table comes from the benchmark in the package. These two commands repeat it:

```bash
F=carnet,pcodec-l8,parquet-zstd3,parquet-snappy,arrow-lz4
python -m carnet.benchmarks --formats $F                               # the sample, offline, in seconds
python -m carnet.benchmarks --formats $F --data itch --stocks QQQ,AA   # the public day, a download of 4.8 GB
```

`parquet-snappy` is Parquet with the settings that pandas uses. The sizes are from 30 December 2026, with pyarrow 26.0.1 and Pcodec
1.1.0. They should come out the same on every machine, and other versions of these two packages may change them a little. The commands
also print times and memory, which depend on the machine, so they are not in the table.

## Method

<!-- include: ../README.md#the-benchmark -->

[Benchmark your own format](BENCHMARKS.md) shows how to add a format or your own tables, and the
[API reference](reference/benchmarks.md) documents every class and function.
