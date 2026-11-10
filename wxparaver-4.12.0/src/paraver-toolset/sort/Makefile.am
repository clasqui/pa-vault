dist-hook:
	mkdir -p $(distdir)/src
	cp -f $(srcdir)/src/*.sh $(distdir)/src

install-exec-hook:
	cp -f ./src/sort-trace.grep.sh      $(DESTDIR)$(bindir) 
	cp -f ./src/sort-trace.awk.sh       $(DESTDIR)$(bindir) 
	cp -f ./src/is-trace-sorted.grep.sh $(DESTDIR)$(bindir) 
	cp -f ./src/is-trace-sorted.awk.sh  $(DESTDIR)$(bindir) 
	cd $(DESTDIR)$(bindir)
	ln -sf sort-trace.grep.sh      $(DESTDIR)$(bindir)/sort-trace.sh
	ln -sf is-trace-sorted.grep.sh $(DESTDIR)$(bindir)/is-trace-sorted.sh

uninstall-hook:
	test -f $(DESTDIR)$(bindir)/sort-trace.awk.sh       && rm -fv $(DESTDIR)$(bindir)/sort-trace.awk.sh
	test -f $(DESTDIR)$(bindir)/sort-trace.grep.sh      && rm -fv $(DESTDIR)$(bindir)/sort-trace.grep.sh
	test -h $(DESTDIR)$(bindir)/sort-trace.sh           && rm -fv $(DESTDIR)$(bindir)/sort-trace.sh
	test -f $(DESTDIR)$(bindir)/is-trace-sorted.awk.sh  && rm -fv $(DESTDIR)$(bindir)/is-trace-sorted.awk.sh
	test -f $(DESTDIR)$(bindir)/is-trace-sorted.grep.sh && rm -fv $(DESTDIR)$(bindir)/is-trace-sorted.grep.sh
	test -h $(DESTDIR)$(bindir)/is-trace-sorted.sh      && rm -fv $(DESTDIR)$(bindir)/is-trace-sorted.sh

# Erases everything which should not be uploaded to CVS
mrproper: distclean
	rm -fr Makefile.in

