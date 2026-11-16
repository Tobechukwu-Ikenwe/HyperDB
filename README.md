# HyperDB

> **Engineering status:** The existing engine runs an in-memory SQL subset and saves whole-file snapshots. A disk-page engine is being built incrementally. See [current status](STATUS.md), [repository audit](docs/audit.md), and [limitations](docs/limitations.md) before relying on durability or concurrency behavior.

The portability program is in progress. Its [repository audit](docs/architecture/PORTABILITY_AUDIT.md), [target architecture](docs/architecture/PORTABLE_ARCHITECTURE.md), and [implementation progress](docs/architecture/IMPLEMENTATION_PROGRESS.md) describe current limits and planned validation. Linux is the only target validated in this checkout; Windows, embedded, RTOS, and bare-metal support are not yet claimed.

HyperDB is an educational C++ database engine with in-memory query execution, versioned file snapshots, and an experimental text-to-SQL Python demo. The C++ engine parses and executes a documented SQL subset, including `SELECT` and single-table writes. The storage API provides snapshots. It also has a B-tree equality index, exact cosine vector search over caller-supplied embeddings, and a local Python bridge that imports small read-only SQLite tables for C++ execution. The model demo can choose SQLite or HyperDB for generated SQL.

## Build and run the C++ engine

Requires a C++20 compiler and CMake 3.25 or newer. The default build fetches pinned GoogleTest and Google Benchmark packages for the test and benchmark targets. Use `-DHYPERDB_BUILD_TESTS=OFF -DHYPERDB_BUILD_BENCHMARKS=OFF` for a core-only build without those packages.

```sh
cmake -S . -B build
cmake --build build -j 4
ctest --test-dir build --output-on-failure
./build/hyperdb
./build/hyperdb 'SELECT Name FROM Department WHERE Budget_in_Billions > 5 ORDER BY Name ASC LIMIT 1'
./build/hyperdb_vector_demo
./build/hyperdb --save-demo /tmp/hyperdb-demo.hdb
./build/hyperdb --db /tmp/hyperdb-demo.hdb 'SELECT Name FROM Department ORDER BY Name'
./build/hyperdb --init /tmp/hyperdb-people.hdb
./build/hyperdb --db /tmp/hyperdb-people.hdb 'CREATE TABLE people (id INTEGER NOT NULL, name TEXT)'
./build/hyperdb --db /tmp/hyperdb-people.hdb "INSERT INTO people VALUES (1, 'Ada')"
./build/hyperdb --db /tmp/hyperdb-people.hdb "UPDATE people SET name = 'Ada Lovelace' WHERE id = 1"
./build/hyperdb --db /tmp/hyperdb-people.hdb 'SELECT id, name FROM people'
./build/hyperdb --index /tmp/hyperdb-people.hdb people id
```

The executable creates a three-row `Department` table for demonstration. Pass one SQL statement as a shell argument; errors print to stderr and return a nonzero exit code. Use `--init` to create an empty snapshot, `--save-demo` to save the sample table, and `--db` to execute one statement per process. `--init` refuses to overwrite an existing file; successful writes through `--db` save the changed snapshot.

The current C++ implementation exposes `execute_statement` and `Database::save(path)` / `Database::load(path)`. Snapshot methods are implemented in the separate `hyperdb_snapshot_compat` target; the shared `hyperdb_core` target does not include snapshot or POSIX file sources. Snapshots include schemas, rows, equality-index definitions, and attached embeddings. UPDATE and DELETE rebuild equality indexes and remap surviving embeddings; each CLI write rewrites the full snapshot. The current format caps a file at 1 GiB, each table at 1 million rows and 512 columns, each text/blob field at 16 MiB, and vector dimensions at 100,000.

An initial C embedding API is available in `include/hyperdb/c_api.h`. It supports single-threaded, in-memory database handles, one-statement execution, and typed result access; `hyperdb_c_example` demonstrates its use. The additive `hdb_database_create_with_allocator` API selects the system allocator, application callbacks, or optional HyperMalloc. Allocator counters cover only the database registries and B-tree node containers currently routed through the resource; they are not a total memory budget. The C API still has no prepared-statement, storage-injection, or persistence API. Result string/blob pointers remain valid until their result handle is destroyed.

To enable HyperMalloc, build/install its CMake package first, then configure HyperDB with `-DHYPERDB_ENABLE_HYPERMALLOC=ON -DCMAKE_PREFIX_PATH=/path/to/hypermalloc/install`. This backend is supported only on Linux 64-bit builds and uses HyperMalloc's process-global allocator. For application-owned memory, configure `HDB_ALLOCATOR_APPLICATION` with aligned allocate/deallocate callbacks and an optional tracked-byte budget. See [memory management](docs/architecture/MEMORY_MANAGEMENT.md) and [allocator integration](docs/architecture/ALLOCATOR_INTEGRATION.md) for coverage boundaries and examples.

`hyperdb_cpp_example` demonstrates direct use of the current C++ engine headers. Those headers are still implementation-facing and do not yet provide a stable C++ ABI.

## Local SQL workbench

Run `cmake --build build -j 4`, then `python3 python/local_ui.py` and open `http://127.0.0.1:8765`. Enter a database name, enter one SQL statement, and run it. New databases are created on first use; HyperDB saves and reloads their state behind the interface. Results and errors appear as readable text. The UI runs locally without extra Python packages. The CLI's `--db-json` mode supplies typed results to the UI. Run `./build/hyperdb_workloads` in a terminal for the developer benchmark suite. Use `python3 tests/integration/ui_smoke.py` while the server is running to check the UI API.

Snapshot CLI modes (`--init`, `--save-demo`, `--db`, and `--index`) require POSIX file locking and leave a `.lock` sidecar file. The CLI holds the lock across load, execution, and save, so concurrent CLI writers serialize. The C++ library itself has no cross-process lock. Saving writes and syncs a temporary sibling on POSIX systems, renames it into place, then syncs the directory. There is no write-ahead log or multi-statement transaction; power-loss recovery has not been fault-injection tested, and guarantees depend on the filesystem and hardware.

Supported grammar: `SELECT *` or column and aggregate projections, `FROM` one table with an optional two-table `INNER JOIN ... ON a = b`, optional `WHERE` comparisons joined by `AND`, `OR`, `NOT` and parentheses, optional one-column `GROUP BY` and aggregate `HAVING`, optional one-column `ORDER BY` with `ASC` or `DESC`, and optional nonnegative integer `LIMIT`. Aggregates are `COUNT`, `SUM`, `AVG`, `MIN`, and `MAX`; `COUNT(*)` is supported. Comparisons support `=`, `==`, `!=`, `<>`, `<`, `<=`, `>`, `>=`; `IS NULL` and `IS NOT NULL` test for missing values. Table and column lookup is ASCII case-insensitive. `NULL` comparisons yield unknown and do not select rows. Quoted identifiers and strings use the existing lexer. This is not full SQL or SQLite compatibility. The write grammar supports `CREATE TABLE name (column type [NOT NULL], ...)`, one-row `INSERT INTO name [(columns)] VALUES (literals)`, `UPDATE name SET column = literal [, ...] [WHERE predicate]`, and `DELETE FROM name [WHERE predicate]`. Omitted INSERT columns take their schema defaults (NULL unless set through C++). Types are metadata; no coercion or primary-key uniqueness is enforced. Table aliases, outer joins, multiple group keys, arithmetic, SQL index DDL, and multi-statement transactions are not implemented. The C++ engine executes on in-memory tables; the bridge imports a fresh copy per query and does not use snapshots.

`Database::create_index(table, column)` builds a B-tree; `hyperdb --index SNAPSHOT TABLE COLUMN` creates and saves one through the CLI. Simple equality predicates can use it. `Database::create_vector_index`, `set_embedding`, and `vector_search` provide exact cosine search and a simple metadata filter. Embeddings are supplied by callers; HyperDB does not generate them or provide approximate nearest-neighbor search.

## Python experiment

`python/app.py` is a local Streamlit natural-language query demo. Enter a path to an application-owned SQLite file (the Spider `department_management` file is the default example), ask a question, and the app generates SQL and runs it in one step. The selected file is opened read-only, results are capped at 100 displayed rows, and generated SQL is available under **Show generated SQL**. The default SQLite backend queries the full connected database. The optional HyperDB C++ backend imports table data into the in-memory engine and is limited to its supported SELECT grammar, two tables, 10,000 rows per table, and one million candidate join pairs. The local Text-to-SQL checkpoint under `hyperdb-text2sql/` and compatible Python packages (`streamlit`, `transformers`, `torch`, `pandas`, and tokenizer dependencies) are required. Run from the repository root with `streamlit run python/app.py`; `.streamlit/config.toml` binds it to localhost because users can select local file paths. This is a Python app-level SQLite connector; the C/C++ embedding API still does not open SQLite files, and model accuracy has not been measured. Schemas and questions above the model's 512-token input limit are rejected. Do not expose this demo to untrusted users; it has no authentication or per-user database access controls.

For a model-free bridge example, build the project and run `PYTHONPATH=python python3 -c "from hyperdb_bridge import execute_sqlite_query; print(execute_sqlite_query('data/text2sql/spider_data/database/department_management/department_management.sqlite', 'SELECT Name FROM department LIMIT 2'))"`.

## Benchmarks

Build a Release configuration and run the same deterministic equality workload in both engines:

```sh
cmake -S . -B build-release -DCMAKE_BUILD_TYPE=Release
cmake --build build-release -j 4
./build-release/hyperdb_benchmark --benchmark_repetitions=7 --benchmark_filter='BM_Equality.*100000' --benchmark_out=equality.json --benchmark_out_format=json
python3 benchmarks/baselines/sqlite_baseline.py 100000 200
```

Google Benchmark reports repeated scan and indexed lookup measurements in JSON. Python/SQLite uses cached prepared statements while HyperDB parses each query, and setup time is excluded. Treat results as workload-specific measurements, not a general engine ranking.

Run `./build/hyperdb_workloads` for a broader HyperDB suite covering parsing, scans, sorting, grouping, index construction and lookup, joins, vector search, writes, and snapshot I/O. See [benchmark notes](docs/BENCHMARKS.md) for measurements and the executor changes they motivated.

## Project documents

- [Roadmap](docs/ROADMAP.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Portability audit](docs/architecture/PORTABILITY_AUDIT.md)
- [Portable architecture plan](docs/architecture/PORTABLE_ARCHITECTURE.md)
- [Portability implementation progress](docs/architecture/IMPLEMENTATION_PROGRESS.md)
- [CI/CD workflows and required checks](docs/CI_CD.md)
- [Design decisions](docs/DESIGN_DECISIONS.md)
- [Learning guide](docs/LEARNING_GUIDE.md)
- [Development log](docs/DEVELOPMENT_LOG.md)
- [Insurance data provenance](docs/DATA_PROVENANCE.md)

The [development log](docs/DEVELOPMENT_LOG.md) records one local benchmark run and its limits.
