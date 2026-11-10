#!/bin/sh
# Rebuild matching patched kernel, renderer, GUI, and toolset locally.
# Uses the private SDK already extracted under .deps/paraver/root/usr.
set -eu
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
SDK="$ROOT/.deps/paraver/root/usr"
PREFIX="$ROOT/build-custom/install"
KERNEL="$ROOT/wxparaver-4.12.0/src/paraver-kernel"
TRIPLET=$(gcc -dumpmachine)
LIB="$SDK/lib/$TRIPLET"
JOBS=${JOBS:-2}
case "$JOBS" in 1|2) ;; *) printf '%s\n' 'JOBS must be 1 or 2 for this memory-bounded build.' >&2; exit 2;; esac
if [ ! -f "$SDK/include/boost/version.hpp" ] || [ ! -x "$LIB/wx/config/gtk3-unicode-3.2" ]; then
  printf '%s\n' 'Private SDK missing; see docs/CUSTOM_PARAVER_BUILD.md and build-custom/dependencies.json.' >&2
  exit 1
fi
export LD_LIBRARY_PATH="$LIB:$LIB/sdl2-classic${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
mkdir -p "$ROOT/build-custom/kernel" "$ROOT/build-custom/gui" "$ROOT/build-custom/toolset"
printf '%s\n' 'Building patched kernel and paramedir (see build-custom/kernel/rebuild.log)...'
cd "$ROOT/build-custom/kernel"
"$KERNEL/configure" --prefix="$PREFIX" \
  --with-boost="$SDK" --with-boost-libdir="$LIB" --with-debug-level=release \
  CXXFLAGS='-O2 -std=c++17' \
  CPPFLAGS="-I$KERNEL/include -I$KERNEL/api -I$KERNEL -I$KERNEL/utils/include -I$KERNEL/utils/traceparser" \
  LDFLAGS="-Wl,-rpath,$LIB -Wl,-rpath,$PREFIX/lib/paraver-kernel" >reconfigure.log 2>&1
if [ ! -e docs ]; then ln -s "$KERNEL/docs" docs; fi
make -j"$JOBS" install >rebuild.log 2>&1
make installcheck >>rebuild.log 2>&1
printf '%s\n' 'Building patched GUI (see build-custom/gui/rebuild.log)...'
sh "$ROOT/scripts/configure-custom-paraver-gui.sh" >"$ROOT/build-custom/gui/reconfigure.log" 2>&1
cd "$ROOT/build-custom/gui"
make -j1 install >rebuild.log 2>&1
make installcheck >>rebuild.log 2>&1
printf '%s\n' 'Building standard trace tools...'
cd "$ROOT/build-custom/toolset"
"$ROOT/wxparaver-4.12.0/src/paraver-toolset/configure" --prefix="$PREFIX" \
  --with-debug-level=release CXXFLAGS='-O2 -std=c++17' >reconfigure.log 2>&1
if [ ! -e sort/src ]; then
  ln -s "$ROOT/wxparaver-4.12.0/src/paraver-toolset/sort/src" sort/src
fi
make -j1 install >rebuild.log 2>&1
cd "$ROOT/wxparaver-4.12.0/src/paraver-cfgs"
bash ./install.sh "$PREFIX"
printf 'Installed at %s\nLaunch with %s/scripts/paraver-evidence.sh\n' "$PREFIX" "$ROOT"
