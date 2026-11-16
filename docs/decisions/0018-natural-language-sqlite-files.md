# ADR 0018: Natural-language queries over application SQLite files

- Status: Accepted
- Date: 2026-11-15

## Context

The Streamlit Text-to-SQL demo hardcoded the bundled Spider
`department_management.sqlite` file and required separate generate, review, and
execute actions. The Python bridge accepts another SQLite path, but imports
whole referenced tables into the in-memory C++ engine and rejects tables above
10,000 rows. The C embedding API creates in-memory databases only. Neither path
is a general file-backed database connection.

## Decision

Make the Streamlit app accept an application-provided SQLite file path, with
the Spider file retained only as its default demo fixture. Introspect table and
view schemas from the selected file, provide the schema and natural-language
question to the existing local model, then generate and execute in one user
action. Show the result first and place generated SQL in a collapsed disclosure.

The default execution backend runs a query directly against the selected
SQLite file opened in read-only mode. An SQLite authorizer rejects writes,
attachment, and other non-query operations; a progress handler enforces a query
timeout, and result display is capped at 100 rows. Keep the existing HyperDB C++
bridge as an explicit alternate backend and label its existing limits: SELECT
subset, at most two tables, 10,000 rows per table, and one million candidate
join pairs.

Bind the demo server to localhost because its user-selected path is readable by
the Streamlit process. This prototype has no authentication or per-user access
control and must not be exposed to untrusted users.

## Alternatives

- Keep the bundled file hardcoded: rejected because application files cannot be
  connected.
- Use the C++ bridge as the only backend: rejected because it copies whole
  tables, has a 10,000-row cap, and cannot serve arbitrary SQLite files today.
- Claim all generated SQL runs through HyperDB's core: rejected because the
  current in-memory engine does not directly open SQLite files. The direct
  SQLite backend is clearly identified as such.

## Limits and follow-up

This first connection supports SQLite files only. It does not add a C/C++
file-backed connection API or native SQLite storage support to the C++ core.
Model output can be wrong; users can reveal the generated SQL, and SQLite
validation errors are reported. Schemas and questions over 512 model tokens are
rejected rather than silently truncated. Broader database formats require
separate connector adapters. A future HyperDB-owned disk execution path needs
the page store integrated with SQL execution before it can replace the current
bounded bridge import.
