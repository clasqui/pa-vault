bin_PROGRAMS = prvstats

prvstats_SOURCES = \
 src/prvstats.cpp \
 src/prvstats.h

prvstats_LDADD = -lm

uninstall-hook:
	test $(DESTDIR)$(bindir)/prvstats && rm -fv $(DESTDIR)$(bindir)/prvstats
	test $(DESTDIR)$(bindir)/prvstats.exe && rm -fv $(DESTDIR)$(bindir)/prvstats.exe

mrproper: distclean
	rm -fr Makefile.in

