SUBDIRS = src

ACLOCAL_AMFLAGS = -I m4 -I ./src/paraver-kernel/m4 -I ./src/wxparaver/m4

install:
	cd ./src && make install

clean:
	cd ./src && make clean

dist-hook:
	cp -ap ./mac $(distdir)

mrproper: distclean
	rm -fr configure.scan  autom4te.cache config.h.in config.h.in~ configure Makefile.in config.guess autoscan.log config.log config.status aclocal.m4 config.sub install-sh ltmain.sh missing

        
