#                                               -*- Autoconf -*-
# Process this file with autoconf to produce a configure script.

AC_PREREQ([2.68])
AC_INIT([paraver-toolset], [0.2], [paraver@bsc.es])
AC_CONFIG_SRCDIR([prvstats/src/prvstats.h])
AC_CONFIG_HEADERS([config.h])

AC_CONFIG_MACRO_DIR([m4])

AM_INIT_AUTOMAKE([subdir-objects])

test "x$prefix" = xNONE && prefix=$ac_default_prefix

: ${CFLAGS=""}
: ${CXXFLAGS=""}

# Checks for programs.
AC_PROG_CC(gcc xlc cc)
AC_PROG_CXX(g++ xlC CC)
AC_PROG_CPP
AC_PROG_CXXCPP

# Checks for libraries.

# Checks for header files.
AC_CHECK_HEADERS([stdlib.h string.h])

# Checks for typedefs, structures, and compiler characteristics.

# Checks for library functions.
AC_FUNC_MALLOC
AC_CHECK_FUNCS([strchr strdup strrchr strstr])

# Checks for compiling options
AX_PROG_WITH_DEBUG_LEVEL
AM_CFLAGS="$CPPFLAGS_DEBUG_LEVEL -D_FILE_OFFSET_BITS=64 -D_LARGEFILE64_SOURCE $AM_CFLAGS"
AM_CXXFLAGS="$CPPFLAGS_DEBUG_LEVEL -D_FILE_OFFSET_BITS=64 -D_LARGEFILE64_SOURCE $AM_CXXFLAGS"

AC_SUBST([AM_CXXFLAGS])
AC_SUBST([AM_CFLAGS])

AC_CONFIG_FILES([Makefile prvmerger/Makefile sort/Makefile prvstats/Makefile]) 
AC_OUTPUT
