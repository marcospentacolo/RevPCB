# RevPCB — tareas comunes (Linux, macOS y Windows con GNU make: Git Bash, MSYS2 o «choco install make»).
# En Windows sin make podés usar en su lugar:  powershell -ExecutionPolicy Bypass -File build.ps1 <tarea>
#
#   make venv       crea el entorno virtual .venv e instala las dependencias
#   make run        abre RevPCB desde el código fuente
#   make test       corre las pruebas (en Linux sin pantalla usa Qt «offscreen» solo)
#   make build      compila el ejecutable en dist/ (RevPCB.exe, RevPCB o RevPCB.app)
#   make install    (Linux) instala el ejecutable y el acceso en el menú de aplicaciones del usuario
#   make uninstall  (Linux) lo quita
#   make deps-linux instala las bibliotecas del sistema que necesita Qt (Debian/Ubuntu, Fedora o Arch)
#   make clean      borra build/, dist/ y cachés
#   make distclean  además borra .venv

APP     := RevPCB
VENV    := .venv
VERSION := $(shell sed -n 's/^__version__ = "\(.*\)"/\1/p' revpcb/__init__.py)

ifeq ($(OS),Windows_NT)
    PYTHON ?= python
    BIN    := $(VENV)/Scripts
    PY     := $(BIN)/python.exe
    EXE    := dist/$(APP).exe
    PLATFORM := windows
else
    PYTHON ?= python3
    BIN    := $(VENV)/bin
    PY     := $(BIN)/python
    UNAME  := $(shell uname -s)
    ifeq ($(UNAME),Darwin)
        EXE := dist/$(APP).app
        PLATFORM := macos
    else
        EXE := dist/$(APP)
        PLATFORM := linux
    endif
endif

PREFIX ?= $(HOME)/.local
TESTOUT ?= build/test-output

.PHONY: all help venv dev run test test-full build icons dist install uninstall deps-linux clean distclean

all: build

help:
	@sed -n 's/^#   //p' Makefile

$(PY):
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install --upgrade pip

venv: $(PY)
	$(PY) -m pip install -r requirements.txt

dev: $(PY)
	$(PY) -m pip install -r requirements-dev.txt

run: venv
	$(PY) rev_pcb.py

# En Linux sin servidor gráfico (CI, SSH) Qt dibuja fuera de pantalla
test: venv
ifeq ($(PLATFORM),linux)
	@if [ -z "$$DISPLAY$$WAYLAND_DISPLAY" ]; then export QT_QPA_PLATFORM=offscreen; fi; \
	$(PY) tools/run_tests.py $(TESTOUT)
else
	$(PY) tools/run_tests.py $(TESTOUT)
endif

test-full: venv
	$(PY) tools/run_tests.py $(TESTOUT) --completo

icons: dev
	QT_QPA_PLATFORM=offscreen $(PY) tools/make_platform_icons.py

build: dev
	$(PY) -m PyInstaller --noconfirm --clean RevPCB.spec
	@echo "Listo: $(EXE)"

# Paquete comprimido para publicar (RevPCB-<versión>-<sistema>.zip / .tar.gz)
dist: build
ifeq ($(PLATFORM),windows)
	cd dist && powershell -NoProfile -Command "Compress-Archive -Force -Path $(APP).exe -DestinationPath $(APP)-$(VERSION)-windows.zip"
else ifeq ($(PLATFORM),macos)
	cd dist && ditto -c -k --keepParent $(APP).app $(APP)-$(VERSION)-macos.zip
else
	tar -C dist -czf dist/$(APP)-$(VERSION)-linux-$(shell uname -m).tar.gz $(APP)
endif

install: build
ifeq ($(PLATFORM),linux)
	install -Dm755 dist/$(APP) $(PREFIX)/bin/revpcb
	install -Dm644 revpcb/revpcb.png $(PREFIX)/share/icons/hicolor/256x256/apps/revpcb.png
	install -Dm644 packaging/linux/revpcb.xml $(PREFIX)/share/mime/packages/revpcb.xml
	sed 's|^Exec=.*|Exec=$(PREFIX)/bin/revpcb %f|' packaging/linux/revpcb.desktop > /tmp/revpcb.desktop
	install -Dm644 /tmp/revpcb.desktop $(PREFIX)/share/applications/revpcb.desktop
	-update-mime-database $(PREFIX)/share/mime 2>/dev/null
	-update-desktop-database $(PREFIX)/share/applications 2>/dev/null
	-gtk-update-icon-cache -q $(PREFIX)/share/icons/hicolor 2>/dev/null
	@echo "Instalado en $(PREFIX)/bin/revpcb (y en el menú de aplicaciones)"
else
	@echo "make install es para Linux. En Windows usá dist/$(APP).exe; en macOS arrastrá dist/$(APP).app a Aplicaciones."
endif

uninstall:
	rm -f $(PREFIX)/bin/revpcb $(PREFIX)/share/applications/revpcb.desktop \
	      $(PREFIX)/share/icons/hicolor/256x256/apps/revpcb.png $(PREFIX)/share/mime/packages/revpcb.xml
	-update-mime-database $(PREFIX)/share/mime 2>/dev/null
	-update-desktop-database $(PREFIX)/share/applications 2>/dev/null

# Bibliotecas que Qt 6 necesita en Linux (las ruedas de PySide6 traen Qt, pero no estas del sistema)
deps-linux:
	@if command -v apt-get >/dev/null; then \
	  sudo apt-get update && sudo apt-get install -y python3 python3-venv python3-pip binutils \
	    libegl1 libgl1 libglib2.0-0 libfontconfig1 libdbus-1-3 libxkbcommon0 libxkbcommon-x11-0 \
	    libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 \
	    libxcb-shape0 libxcb-xinerama0 libxcb-xfixes0 libxcb-xkb1 libxrender1 libxi6; \
	elif command -v dnf >/dev/null; then \
	  sudo dnf install -y python3 python3-pip binutils mesa-libEGL mesa-libGL fontconfig dbus-libs \
	    libxkbcommon libxkbcommon-x11 xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms \
	    xcb-util-renderutil; \
	elif command -v pacman >/dev/null; then \
	  sudo pacman -S --needed python python-pip binutils libglvnd fontconfig dbus libxkbcommon-x11 \
	    xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil; \
	else \
	  echo "No reconozco el gestor de paquetes: instalá a mano libxcb-cursor, libxkbcommon-x11 y libEGL."; \
	fi

clean:
	rm -rf build dist *.egg-info
	find . -name __pycache__ -type d -prune -not -path "./$(VENV)/*" -exec rm -rf {} +

distclean: clean
	rm -rf $(VENV)
