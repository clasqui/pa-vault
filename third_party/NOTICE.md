# Vendored dependencies

## SQLite 3.50.4

`sqlite3.c` and `sqlite3.h` are the unmodified official amalgamation from:
https://www.sqlite.org/2025/sqlite-amalgamation-3500400.zip

SQLite is public domain. The public-domain dedication is included at the top of both vendored files. See https://www.sqlite.org/copyright.html.

## nlohmann JSON 3.12.0

`nlohmann/json.hpp` is the official single-header release:
https://raw.githubusercontent.com/nlohmann/json/v3.12.0/single_include/nlohmann/json.hpp

MIT license: `nlohmann/LICENSE.MIT` (vendored unmodified).

## System dependency

The C++ core links OpenSSL libcrypto for streaming SHA-256 of small managed CFG/artifact files. External trace files are stat-referenced, never copied or hashed by default. OpenSSL is not vendored.
