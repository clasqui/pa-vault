#SUBDIRS = common-files ptools_common_files/trunk paraver-kernel wxparaver paraver-toolset
SUBDIRS = paraver-kernel wxparaver paraver-toolset

install:
	cd ./paraver-kernel      && make install
	cd ./wxparaver           && make install
	cd ./paraver-toolset     && make install
	cd ./paraver-cfgs        && ./install.sh $(DESTDIR)$(prefix)

uninstall:
	cd ./paraver-kernel      && make uninstall
	cd ./wxparaver           && make uninstall
	cd ./paraver-toolset     && make uninstall
	cd ./paraver-cfgs        && ./uninstall.sh $(DESTDIR)$(prefix)

clean:
	cd ./paraver-kernel      && make clean
	cd ./wxparaver           && make clean
	cd ./paraver-toolset     && make clean

dist-hook:
	cd ./paraver-cfgs        && ./install-dist.sh ../$(distdir)
