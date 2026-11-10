bin_PROGRAMS = prvmerger

prvmerger_SOURCES = \
 src/prvmerger.c 

prvmerger_LDADD = -lm

uninstall-hook:
	test $(DESTDIR)$(bindir)/prvmerger && rm -fv $(DESTDIR)$(bindir)/prvmerger
	test $(DESTDIR)$(bindir)/prvmerger.exe && rm -fv $(DESTDIR)$(bindir)/prvmerger.exe

mrproper: distclean
	rm -fr Makefile.in

