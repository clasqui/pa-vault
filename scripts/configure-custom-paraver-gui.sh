#!/bin/sh
# Configure the patched GUI against the private SDK and custom kernel prefix.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
SDK="$ROOT/.deps/paraver/root/usr"
TRIPLET=$(gcc -dumpmachine)
LIB="$SDK/lib/$TRIPLET"
export LD_LIBRARY_PATH="$LIB:$LIB/sdl2-classic${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
mkdir -p "$ROOT/build-custom/gui"
cd "$ROOT/build-custom/gui"
PARAVER_PACKAGE_BUILD=yes "$ROOT/wxparaver-4.12.0/src/wxparaver/configure" \
  --prefix="$ROOT/build-custom/install" \
  --with-paraver="$ROOT/build-custom/install" \
  --with-wx-config="$LIB/wx/config/gtk3-unicode-3.2" \
  --with-wx-prefix="$SDK" \
  --with-boost="$SDK" --with-boost-libdir="$LIB" \
  --without-boost-system --with-debug-level=release \
  CXXFLAGS='-O2 -std=c++17' \
  CPPFLAGS="-I$ROOT/wxparaver-4.12.0/src/wxparaver/include -I$ROOT/wxparaver-4.12.0/src/wxparaver/icons -I$ROOT/wxparaver-4.12.0/src/paraver-kernel -I$ROOT/wxparaver-4.12.0/src/paraver-kernel/api -I$ROOT/wxparaver-4.12.0/src/paraver-kernel/include -I$ROOT/build-custom/kernel -I$ROOT/wxparaver-4.12.0/src/paraver-kernel/utils/traceparser" \
  LDFLAGS="-Wl,-rpath,$LIB -Wl,-rpath,$LIB/sdl2-classic -Wl,-rpath,$ROOT/build-custom/install/lib/paraver-kernel"
# The upstream install hook references ./docs rather than $(srcdir)/docs.
# Supply that source resource directory in this out-of-tree build only.
if [ ! -e docs ]; then
  ln -s "$ROOT/wxparaver-4.12.0/src/wxparaver/docs" docs
fi
