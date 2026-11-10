#                                               -*- Autoconf -*-
# Process this file with autoconf to produce a configure script.

AC_PREREQ([2.68])
AC_INIT([wxparaver], 4.12.0, [paraver@bsc.es])
# why?
AC_CONFIG_SRCDIR([src/paraver-kernel/utils/include/vectorutils.h])
AC_CONFIG_HEADERS([config.h])

AM_INIT_AUTOMAKE([tar-ustar])

: ${CFLAGS=""}
: ${CXXFLAGS=""}

# Checks for programs.
AC_PROG_CXX
AC_PROG_CC
AC_PROG_INSTALL

# Checks for libraries.

# Checks for header files.
AC_CHECK_HEADERS([inttypes.h stdint.h])

# Checks for typedefs, structures, and compiler characteristics.
AC_HEADER_STDBOOL
AC_C_INLINE
AC_TYPE_INT16_T
AC_TYPE_INT32_T
AC_TYPE_INT64_T
AC_TYPE_INT8_T
AC_TYPE_UINT16_T
AC_TYPE_UINT32_T
AC_TYPE_UINT64_T
AC_TYPE_UINT8_T

ac_configure_args="$ac_configure_args PARAVER_PACKAGE_BUILD=yes"

AC_CONFIG_SUBDIRS([src/paraver-kernel src/wxparaver src/paraver-toolset])
AC_CONFIG_MACRO_DIR([m4])
AC_CONFIG_FILES([Makefile src/Makefile])
AC_OUTPUT

