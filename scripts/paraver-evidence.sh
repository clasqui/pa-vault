#!/bin/sh
# Launch this project's patched GUI without replacing the installed Paraver.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
PREFIX="$ROOT/build-custom/install"
SDK="$ROOT/.deps/paraver/root/usr"
TRIPLET=$(gcc -dumpmachine)
LIB="$SDK/lib/$TRIPLET"
if [ ! -x "$PREFIX/bin/wxparaver.bin" ]; then
  printf '%s\n' 'Custom Paraver is not built: expected build-custom/install/bin/wxparaver.bin' >&2
  exit 1
fi
export PARAVER_HOME="$PREFIX"
export PATH="$ROOT/build:$PREFIX/bin:$PATH"
export PARAMEDIR="${PARAMEDIR:-$PREFIX/bin/paramedir}"
export LD_LIBRARY_PATH="$PREFIX/lib/paraver-kernel:$LIB:$LIB/sdl2-classic${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export GDK_BACKEND="${GDK_BACKEND:-x11}"
exec "$PREFIX/bin/wxparaver.bin" "$@"
