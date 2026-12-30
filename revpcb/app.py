"""Ventana principal de RevPCB."""
import copy
import json
import os
import sys
import time
import zipfile

from PySide6.QtCore import QObject, QRunnable, QSettings, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QKeySequence, QPalette
from PySide6.QtWidgets import (QApplication, QFileDialog, QLabel, QMainWindow, QMessageBox, QTabWidget)

from . import __version__, imaging
from . import model as M
from .board_tab import BoardTab
from .images_tab import SIDE_TITLE, ImagesTab
from .netlist_tab import NetlistTab
from .sch_tab import SchematicTab

APP = "RevPCB"
EXT = ".rpcb"
IMG_FILTER = "Imágenes (*.jpg *.jpeg *.png *.bmp *.tif *.tiff *.webp);;Todos los archivos (*)"


def resource(name):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(base, "revpcb", name)
    return p if os.path.exists(p) else os.path.join(os.path.dirname(os.path.abspath(__file__)), name)


# ===================================================================== procesamiento en segundo plano

class Job(QRunnable):
    def __init__(self, proc, side, file, orig, info, aspect, geo_cache):
        super().__init__()
        self.proc, self.side, self.file, self.orig = proc, side, file, orig
        self.info, self.aspect, self.geo_cache = info, aspect, geo_cache

    def run(self):
        try:
            gk = self.file + imaging.geometry_key(self.info, self.aspect)
            if self.geo_cache and self.geo_cache[0] == gk:
                geo = self.geo_cache[1]
            else:
                geo = imaging.geometry(self.orig, self.info, self.aspect)
            out = imaging.apply_filters(geo, self.info["params"])
            pk = gk + imaging.params_key(self.info["params"])
            result = (self.side, self.file, gk, geo, pk, out, "")
        except Exception as e:  # noqa
            result = (self.side, self.file, "", None, "", None, str(e))
        try:
            self.proc.finished_job.emit(*result)
        except RuntimeError:
            pass   # la ventana ya se cerró


class Processor(QObject):
    done = Signal(str)
    finished_job = Signal(str, str, str, object, str, object, str)

    def __init__(self, app):
        super().__init__()
        self.app = app
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(2)
        self.running, self.again = set(), set()
        self.finished_job.connect(self._finished)

    def busy_sides(self):
        return set(self.running)

    def request(self, side):
        if side in self.running:
            self.again.add(side)
            return
        info = self.app.project["images"].get(side)
        orig = self.app.original(side)
        if info is None or orig is None:
            return
        cache = self.app.cache.get(side, {})
        geo_cache = (cache.get("gk"), cache.get("geo")) if cache.get("file") == info["file"] else None
        self.running.add(side)
        self.pool.start(Job(self, side, info["file"], orig, copy.deepcopy(info), self.app.aspect(), geo_cache))
        self.app.on_busy()

    def _finished(self, side, file, gk, geo, pk, out, err):
        self.running.discard(side)
        if err:
            self.app.status(f"Error procesando la imagen: {err}")
        elif out is not None:
            self.app.cache[side] = {"file": file, "gk": gk, "geo": geo, "pk": pk, "out": out}
            self.app.board_cache.pop(side, None)
        if side in self.again:
            self.again.discard(side)
            self.request(side)
        self.app.on_processed(side)
        self.done.emit(side)


# ===================================================================== ventana

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("RevPCB", "RevPCB")
        self.project = M.new_project()
        self.path = None
        self.dirty = False
        self.blobs = {}          # nombre de archivo → bytes de la foto original
        self.orig_cache = {}     # nombre → imagen decodificada
        self.pix_cache = {}      # nombre → QPixmap original
        self.cache = {}          # cara → resultados procesados
        self.board_cache = {}    # cara → (clave, QPixmap en el plano de la placa)
        self.undo_stack, self.redo_stack = [], []
        self.last_touch = 0
        self.processor = Processor(self)
        self.setWindowTitle(APP)
        self.setWindowIcon(QIcon(resource("revpcb.ico")))
        # que entre en la pantalla (con la escala de Windows al 125 % o más, 1500 × 920 no entra)
        scr = QApplication.primaryScreen()
        av = scr.availableGeometry() if scr else None
        if av is not None:
            self.resize(min(1500, av.width() - 40), min(920, av.height() - 60))
        else:
            self.resize(1500, 920)

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.images_tab = ImagesTab(self)
        self.board_tab = BoardTab(self)
        self.netlist_tab = NetlistTab(self)
        self.schematic_tab = SchematicTab(self)
        self.tabs.addTab(self.images_tab, "  1 · Imágenes  ")
        self.tabs.addTab(self.board_tab, "  2 · Componentes y nodos  ")
        self.tabs.addTab(self.netlist_tab, "  3 · Netlist  ")
        self.tabs.addTab(self.schematic_tab, "  4 · Esquemático  ")
        self.tabs.currentChanged.connect(self.on_tab)
        self.setCentralWidget(self.tabs)
        self.st_info = QLabel()
        self.statusBar().addPermanentWidget(self.st_info)
        self.make_menus()
        self.set_dirty(False)
        self.refresh_all()

    # ------------------------------------------------------------ menús
    def make_menus(self):
        def act(text, slot, key=None):
            a = QAction(text, self)
            a.triggered.connect(slot)
            if key:
                a.setShortcut(QKeySequence(key))
            return a

        m = self.menuBar().addMenu("&Archivo")
        m.addAction(act("Nuevo relevamiento", self.new_project, "Ctrl+Shift+N"))
        m.addAction(act("Abrir…", self.open_project, "Ctrl+O"))
        self.recent_menu = m.addMenu("Recientes")
        self.update_recent()
        m.addAction(act("Guardar", self.save_project, "Ctrl+S"))
        m.addAction(act("Guardar como…", self.save_as, "Ctrl+Shift+S"))
        m.addSeparator()
        m.addAction(act("Cargar foto cara superior…", lambda: self.load_image_dialog("top")))
        m.addAction(act("Cargar foto cara inferior…", lambda: self.load_image_dialog("bottom")))
        m.addAction(act("Exportar imágenes procesadas…", self.export_images))
        m.addAction(act("Exportar netlist…", lambda: (self.tabs.setCurrentWidget(self.netlist_tab),
                                                      self.netlist_tab.export())))
        m.addSeparator()
        m.addAction(act("Salir", self.close))
        m = self.menuBar().addMenu("&Editar")
        self.a_undo = act("Deshacer", self.undo, "Ctrl+Z")
        self.a_redo = act("Rehacer", self.redo, "Ctrl+Y")
        m.addAction(self.a_undo)
        m.addAction(self.a_redo)
        m.addSeparator()
        m.addAction(act("Nombre del relevamiento…", self.edit_title))
        self.view_menu = self.menuBar().addMenu("&Vista")
        self.view_menu.aboutToShow.connect(self.fill_view_menu)
        QTimer.singleShot(0, self.restore_blocks)
        m = self.menuBar().addMenu("Ay&uda")
        m.addAction(act("Cómo usarlo", self.show_help, "F1"))
        m.addAction(act("Acerca de", lambda: QMessageBox.about(
            self, APP, f"<b>{APP} {__version__}</b><br>Ingeniería inversa y relevamiento de circuitos impresos."
                       "<br><br>Módulos: imágenes · componentes y nodos · netlist · esquemático"
                       "<br><br>Símbolos: bibliotecas oficiales de KiCad (CC-BY-SA 4.0 con excepción de uso libre en diseños).")))

    # ------------------------------------------------------------ menú «Vista»
    def blocks(self):
        """(clave, texto, ¿visible?, función para cambiarlo) de cada bloque que se puede ocultar."""
        bt, it = self.board_tab, self.images_tab
        out = [("board/" + k, f"Componentes y nodos: {txt}", lambda k=k: bt.block_visible(k),
                lambda on, k=k: bt.set_block(k, on)) for k, txt in bt.BLOCKS]
        out += [("images/left", "Imágenes: columna izquierda", lambda: it.left_col.isVisibleTo(it),
                 it.left_col.setVisible),
                ("images/right", "Imágenes: columna derecha", lambda: it.right_col.isVisibleTo(it),
                 it.right_col.setVisible),
                ("statusbar", "Barra de estado (abajo)", lambda: self.statusBar().isVisibleTo(self),
                 self.statusBar().setVisible)]
        return out

    def fill_view_menu(self):
        m = self.view_menu
        m.clear()
        m.addSection("Mostrar")
        for key, txt, vis, setter in self.blocks():
            a = m.addAction(txt)
            a.setCheckable(True)
            a.setChecked(bool(vis()))
            a.toggled.connect(lambda on, key=key, setter=setter: self.set_block(key, setter, on))
        m.addSeparator()
        m.addAction("Mostrar todo", self.show_all_blocks)

    def set_block(self, key, setter, on):
        setter(on)
        QSettings().setValue(f"view/{key}", bool(on))

    def show_all_blocks(self):
        for key, _, vis, setter in self.blocks():
            if not vis():
                self.set_block(key, setter, True)

    def restore_blocks(self):
        """Lo que se había ocultado con «Vista» queda oculto al volver a abrir."""
        st = QSettings()
        for key, _, vis, setter in self.blocks():
            v = st.value(f"view/{key}")
            if v is not None and str(v).lower() in ("false", "0"):
                setter(False)

    # ------------------------------------------------------------ estado
    def status(self, text, ms=5000):
        self.statusBar().showMessage(text, ms)

    def set_dirty(self, dirty=True):
        self.dirty = dirty
        name = os.path.basename(self.path) if self.path else "Sin título"
        title = self.project.get("title")
        self.setWindowTitle(f"{'● ' if dirty else ''}{name}{' — ' + title if title else ''} — {APP}")
        self.update_info()

    def update_info(self):
        b = self.project["board"]
        sides = [SIDE_TITLE[s].split(" (")[0] for s in ("top", "bottom") if s in self.project["images"]]
        txt = " + ".join(sides) if sides else "sin fotos"
        if b["w"]:
            txt += f"  ·  plano {b['w']}×{b['h']} px"
        if self.px_per_mm():
            txt += f" ({self.px_per_mm():.1f} px/mm)"
        self.st_info.setText(txt)
        bt = getattr(self, "board_tab", None)
        if bt is not None and hasattr(bt, "calib_btn"):
            bt.update_calib_btn()

    def push_undo(self, state=None):
        self.undo_stack.append(state if state is not None else json.dumps(self.project))
        if len(self.undo_stack) > 300:
            self.undo_stack.pop(0)
        self.redo_stack.clear()
        self.set_dirty()

    def touch_undo(self):
        """Para controles deslizantes: un solo paso de deshacer por cada ráfaga de cambios."""
        now = time.monotonic()
        if now - self.last_touch > 1.2:
            self.push_undo()
        self.last_touch = now

    def restore(self, state):
        """Vuelve a un estado guardado, pero la escala calibrada queda (no se deshace: es de todo el proyecto)."""
        ppm = self.project["board"].get("ppm")
        self.project = json.loads(state)
        if ppm:
            self.project["board"]["ppm"] = ppm
        self.after_restore()

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(json.dumps(self.project))
            self.restore(self.undo_stack.pop())

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(json.dumps(self.project))
            self.restore(self.redo_stack.pop())

    def after_restore(self):
        self.last_touch = 0
        self.set_dirty()
        for s in self.project["images"]:
            self.request_process(s)
        self.refresh_all()

    def refresh_all(self):
        self.images_tab.refresh()
        self.board_tab.refresh()
        if self.tabs.currentWidget() is self.netlist_tab:
            self.netlist_tab.refresh()
        self.schematic_tab.refresh()
        self.update_info()

    def on_tab(self, i):
        w = self.tabs.widget(i)
        if w is self.netlist_tab:
            self.netlist_tab.refresh()
        elif w is self.schematic_tab:
            self.schematic_tab.on_show()
        elif w is self.board_tab:
            self.board_tab.update_images()
            if not getattr(self, "_board_fitted", False):
                self._board_fitted = True
                self.board_tab.view.fit(self.board_tab.board_rect())
            self.board_tab.view.setFocus()

    def show_net(self, net):
        self.tabs.setCurrentWidget(self.board_tab)
        self.board_tab.set_highlight(net)
        self.board_tab.set_current_net(net)

    # ------------------------------------------------------------ imágenes
    def original(self, side):
        info = self.project["images"].get(side)
        if not info or info["file"] not in self.blobs:
            return None
        f = info["file"]
        if f not in self.orig_cache:
            self.orig_cache[f] = imaging.decode(self.blobs[f])
        return self.orig_cache[f]

    def original_pixmap(self, side):
        info = self.project["images"].get(side)
        img = self.original(side)
        if img is None:
            return None
        if info["file"] not in self.pix_cache:
            self.pix_cache[info["file"]] = imaging.to_pixmap(img)
        return self.pix_cache[info["file"]]

    def processed(self, side):
        info = self.project["images"].get(side)
        c = self.cache.get(side)
        if info and c and c["file"] == info["file"]:
            return c["out"]
        return None

    def geometry_image(self, side):
        info = self.project["images"].get(side)
        c = self.cache.get(side)
        if info and c and c["file"] == info["file"]:
            return c["geo"]
        return None

    def aspect(self):
        b = self.project["board"]
        if b["width_mm"] > 0 and b["height_mm"] > 0:
            return b["height_mm"] / b["width_mm"]
        return None

    def px_per_mm(self):
        b = self.project["board"]
        if b.get("ppm"):
            return b["ppm"]          # calibrada midiendo una distancia conocida
        return b["w"] / b["width_mm"] if b["w"] and b["width_mm"] > 0 else None

    def scale_source(self):
        b = self.project["board"]
        if b.get("ppm"):
            return "calibrada"
        return "por el ancho de la placa" if self.px_per_mm() else None

    def request_process(self, side):
        self.processor.request(side)

    def on_busy(self):
        self.images_tab.on_busy()

    def images_changed(self, side, reprocess=True):
        self.set_dirty()
        self.board_cache.pop(side, None)
        if reprocess and side in self.project["images"]:
            self.request_process(side)
        if side not in self.project["images"]:
            self.cache.pop(side, None)
        self.board_tab.update_images()
        self.update_info()

    def on_processed(self, side):
        out = self.processed(side)
        b = self.project["board"]
        if out is not None:
            h, w = out.shape[:2]
            ref_side = "top" if "top" in self.project["images"] else side
            # el plano de la placa lo define la cara superior mientras no haya componentes ubicados
            if side == ref_side and (not b["w"] or not self.project["components"]) and (b["w"], b["h"]) != (w, h):
                b["w"], b["h"] = w, h
                self.board_cache.clear()
                self._board_fitted = False
        self.board_tab.update_images()
        self.images_tab.update_overlay()
        self.update_info()

    def set_overlay(self, mix=None, swap=False):
        ov = self.project["overlay"]
        if mix is not None:
            ov["mix"] = int(mix)
        if swap:
            ov["front"] = "bottom" if ov["front"] == "top" else "top"
        self.images_tab.update_overlay()
        self.board_tab.update_images()

    def board_size(self):
        b = self.project["board"]
        if b["w"] and b["h"]:
            return b["w"], b["h"]
        return 1600, 1000

    def align_matrix(self):
        """(matriz, tipo, error) de la alineación por puntos de la cara inferior, o (None, motivo, None)."""
        info = self.project["images"].get("bottom")
        w, h = self.board_size()
        return imaging.align_matrix(info.get("align") if info else None, w, h)

    def board_pixmap(self, side, aligned=True):
        """Cara en el plano de la placa. La inferior va espejada y, si se marcaron puntos de alineación,
        corregida para coincidir con la superior (aligned=False: sin esa corrección, para marcar los puntos)."""
        info = self.project["images"].get(side)
        out = self.processed(side)
        if info is None or out is None:
            return None
        w, h = self.board_size()
        flip = info["board_flip"] if side == "bottom" else None
        m = None
        if side == "bottom" and aligned:
            m = self.align_matrix()[0]
        ck = side if aligned else side + "_raw"
        key = (self.cache[side]["pk"], w, h, flip, None if m is None else m.round(6).tobytes())
        c = self.board_cache.get(ck)
        if c and c[0] == key:
            return c[1]
        pm = imaging.to_pixmap(imaging.board_image(out, w, h, flip, m))
        self.board_cache[ck] = (key, pm)
        return pm

    def load_image_dialog(self, side):
        folder = self.settings.value("img_dir", "")
        path, _ = QFileDialog.getOpenFileName(self, f"Foto de la {SIDE_TITLE[side].lower()}", folder, IMG_FILTER)
        if not path:
            return False
        self.settings.setValue("img_dir", os.path.dirname(path))
        return self.load_image(side, path)

    def load_image(self, side, path):
        try:
            with open(path, "rb") as f:
                data = f.read()
            imaging.decode(data)
        except Exception as e:
            QMessageBox.critical(self, APP, f"No se pudo abrir la imagen:\n{e}")
            return False
        self.push_undo()
        ext = os.path.splitext(path)[1].lower() or ".png"
        n = 1
        while f"{side}_{n}{ext}" in self.blobs:
            n += 1
        name = f"{side}_{n}{ext}"
        self.blobs[name] = data
        old = self.project["images"].get(side)
        info = M.new_image(name)
        if old:
            info["params"] = old["params"]
            info["board_flip"] = old["board_flip"]
        self.project["images"][side] = info
        self.images_changed(side)
        self.images_tab.refresh()
        self.status(f"Foto cargada: {os.path.basename(path)}")
        return True

    def export_images(self):
        sides = [s for s in ("top", "bottom") if self.processed(s) is not None]
        if not sides:
            QMessageBox.information(self, APP, "No hay imágenes procesadas.")
            return
        folder = QFileDialog.getExistingDirectory(self, "Carpeta para las imágenes")
        if not folder:
            return
        base = os.path.splitext(os.path.basename(self.path))[0] if self.path else "placa"
        for s in sides:
            name = os.path.join(folder, f"{base}_{'superior' if s == 'top' else 'inferior'}.png")
            with open(name, "wb") as f:
                f.write(imaging.encode_png(self.processed(s)))
        self.status(f"Imágenes guardadas en {folder}")

    # ------------------------------------------------------------ archivos
    def confirm_discard(self):
        if not self.dirty:
            return True
        r = QMessageBox.question(self, APP, "Hay cambios sin guardar. ¿Guardarlos?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save_project()
        return r == QMessageBox.Discard

    def reset_state(self, project, path, blobs):
        self.project = M.normalize(project)
        self.path = path
        self.blobs = blobs
        self.orig_cache, self.pix_cache, self.cache, self.board_cache = {}, {}, {}, {}
        self.undo_stack, self.redo_stack = [], []
        self._board_fitted = False
        self.board_tab.sel_comp = self.board_tab.sel_pin = None
        self.board_tab.highlight_net = None
        self.board_tab.current_net = ""
        for s in self.project["images"]:
            self.request_process(s)
        self.set_dirty(False)
        self.refresh_all()

    def new_project(self):
        if self.confirm_discard():
            self.reset_state(M.new_project(), None, {})

    def open_project(self, path=None):
        if not self.confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Abrir relevamiento", self.settings.value("dir", ""),
                                                  f"Relevamiento RevPCB (*{EXT});;Todos los archivos (*)")
        if not path:
            return
        try:
            with zipfile.ZipFile(path) as z:
                project = json.loads(z.read("project.json").decode("utf-8"))
                blobs = {n[7:]: z.read(n) for n in z.namelist() if n.startswith("images/") and len(n) > 7}
        except Exception as e:
            QMessageBox.critical(self, APP, f"No se pudo abrir:\n{e}")
            return
        self.settings.setValue("dir", os.path.dirname(path))
        self.add_recent(path)
        self.reset_state(project, path, blobs)
        self.tabs.setCurrentWidget(self.board_tab if project.get("components") else self.images_tab)

    def save_project(self):
        if not self.path:
            return self.save_as()
        return self.write(self.path)

    def save_as(self):
        start = self.path or os.path.join(self.settings.value("dir", ""), (self.project.get("title") or "placa") + EXT)
        path, _ = QFileDialog.getSaveFileName(self, "Guardar relevamiento", start, f"Relevamiento RevPCB (*{EXT})")
        if not path:
            return False
        if not path.lower().endswith(EXT):
            path += EXT
        self.settings.setValue("dir", os.path.dirname(path))
        return self.write(path)

    def write(self, path):
        used = {i["file"] for i in self.project["images"].values()}
        tmp = path + ".tmp"
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("project.json", json.dumps(self.project, ensure_ascii=False, indent=1))
                for name in used:
                    if name in self.blobs:
                        z.writestr("images/" + name, self.blobs[name], compress_type=zipfile.ZIP_STORED)
            os.replace(tmp, path)
        except Exception as e:
            QMessageBox.critical(self, APP, f"No se pudo guardar:\n{e}")
            return False
        self.path = path
        self.add_recent(path)
        self.set_dirty(False)
        self.status(f"Guardado: {path}")
        return True

    def add_recent(self, path):
        rec = [p for p in (self.settings.value("recent", []) or []) if p != path]
        rec.insert(0, path)
        self.settings.setValue("recent", rec[:8])
        self.update_recent()

    def update_recent(self):
        self.recent_menu.clear()
        rec = self.settings.value("recent", []) or []
        if isinstance(rec, str):
            rec = [rec]
        for p in rec:
            self.recent_menu.addAction(p).triggered.connect(lambda _=False, x=p: self.open_project(x))
        self.recent_menu.setEnabled(bool(rec))

    def edit_title(self):
        from PySide6.QtWidgets import QInputDialog
        t, ok = QInputDialog.getText(self, "Relevamiento", "Nombre del equipo / placa:", text=self.project["title"])
        if ok:
            self.push_undo()
            self.project["title"] = t.strip()
            self.set_dirty()

    def closeEvent(self, e):
        if self.confirm_discard():
            self.processor.pool.waitForDone(3000)
            e.accept()
        else:
            e.ignore()

    def show_help(self):
        QMessageBox.information(self, "Cómo usar " + APP, (
            "<h3>1 · Imágenes</h3>"
            "Cargá la foto de la cara superior (y la inferior si es doble faz). Enderezala con «Detectar la placa» "
            "o marcando las 4 esquinas; si sabés el tamaño real en mm, cargalo. Ajustá brillo, contraste, "
            "saturación, nitidez y ruido hasta ver bien pistas y serigrafía. Para doble faz, «Alinear»: marcá "
            "3 o más puntos iguales (agujeros, pads pasantes) en la superior y los mismos en la inferior; la "
            "inferior se ajusta sola en tamaño, posición y giro (con 4 o más puntos, también en perspectiva)."
            "<h3>2 · Componentes y nodos</h3>"
            "<b>Escala</b>: «Calibrar ▾ → Con un encapsulado estándar» (Shift+K) pone un encapsulado de referencia "
            "(1206, SOT-23, LED 5 mm, SOIC-8, TO-220…) sobre las fotos: no es un componente ni agrega nada, y "
            "mientras calibrás se oculta todo lo demás. Primero andá hasta la zona (rueda: zoom, arrastrar: mover "
            "la vista) y hacé clic sobre uno igual para dejarla ahí; después marcá ◉ Escala (o Giro) en la "
            "ventanita y ajustala con la rueda (Ctrl+rueda: escala, Shift+rueda o R: giro) hasta que calcen los "
            "pads y el cuerpo (en amarillo, con sus medidas). Arrastrándola la movés. «Calibrar» o Enter fija "
            "los px/mm de toda la placa. También se puede midiendo "
            "una distancia conocida con dos clics (K).<br>"
            "<b>Colocar</b>: «+ Componente» (A) abre una ventana aparte con lo último que usaste (tipo, datos, "
            "encapsulado y disposición) y, sobre la foto, una ventanita flotante con las medidas, que se "
            "arrastra desde su título. La ventana se puede cerrar y seguir colocando («Tipo y encapsulado…» la "
            "vuelve a abrir). Andá hasta donde va (rueda: zoom, botón del medio o derecho: mover la vista) y "
            "hacé clic: queda quieto para ajustarlo. Marcá ◉ lo que quieras cambiar (cantidad de pines, paso, "
            "separación o distancia entre lados, tamaño y largo del pad, ancho del cuerpo, todo junto o el giro) "
            "y ajustalo con la rueda hasta que calce en la foto; arrastrándolo lo movés y arrastrando en vacío "
            "movés la vista. Enter, «Colocar» o doble clic lo agrega y sigue con otro igual (Esc lo suelta); "
            "Shift+clic agrega directo, para los repetidos. El tipo «Matriz de conectores N × M» (en conectores) es la "
            "cuadrícula de agujeros o pads de una ficha (filas × columnas, numerada por filas o por columnas) y "
            "arranca con la última que usaste: se calza con ◉ en filas, columnas, paso en X, paso en Y, tamaño y "
            "forma del pad; en KiCad sale como una tira con todos los pines. La «Vía» (VIA1, VIA2…) es como un punto de prueba pero aparte: un anillo con el agujero en el medio, "
            "lleva su nodo y no va al esquemático ni a la lista de materiales. Para un componente irregular, "
            "elegí la disposición «Pines libres» (por ejemplo con el tipo «Otro») y marcá los pines uno por uno "
            "con clics (Enter termina). Hay unos 180 encapsulados genéricos con pads y cuerpo (chips, MELF, SOD, SMA, electrolíticos, "
            "axiales, TO-92/220/247, SOT, DPAK, DIP, SOIC, TSSOP, QFP hasta 256 pines, QFN, PLCC, BGA, tiras, "
            "matrices N × M, JST, borneras…) o disposiciones a mano. Marcá ◉ un valor (paso, separación, tamaño "
            "del pin, cantidad…) y ajustalo con la rueda sobre la foto mientras lo movés; Ctrl+rueda cambia la "
            "escala y Shift+rueda o R lo giran (o «Giro» en grados). En «Pines libres» se recuerda el tamaño del pin. "
            "Con un componente ya puesto, clic derecho → «Dimensiones (E)» vuelve a abrir la ventanita de medidas para corregirlo en vivo, sin "
            "perder los nodos. Lo seleccionado: R lo gira 90°, Shift+rueda de a 5° y «Girar…» los grados que "
            "quieras.<br><b>Selección</b>: Shift+clic agrega, Ctrl+clic agrega o saca, arrastrar en vacío "
            "hace un recuadro (→ lo que entra completo, ← lo que toca); arrastrá para mover el grupo, Ctrl+C / "
            "Ctrl+V / Ctrl+D copian, pegan (siguiendo al mouse, Shift+clic sigue pegando) y duplican: los pegados "
            "salen con referencias nuevas y conservan los nodos; «Limpiar pines ▾» borra de una vez los nodos y/o "
            "los nombres de los pines de lo seleccionado. Botón del medio o derecho arrastrando: mover la vista. "
            "Cada componente puede ser TH (se ve en las dos caras) o SMD de una cara."
            "<br>Para los nodos: hacé clic en uno de la lista «Nodos» (o creá uno con «Nuevo» o Ctrl+N, que crea "
            "Nodo-1, Nodo-2…) y después clic en cada pin que lo forma; Esc o clic derecho en la placa vuelve a "
            "seleccionar. Shift+clic quita, Alt+clic toma el nodo de un pin. "
            "Las líneas finas muestran qué pines ya están unidos. Vistas: 1 «Sup.» (superior), 2 «Inf.» (inferior), "
            "3 «Par» (lado a lado), 4 «Transparencia» (pasando el mouse por la barrita se ven los porcentajes de la "
            "mezcla). Las miniaturas de la derecha se esconden arrastrando su divisor hasta el borde y vuelven con "
            "«◀». F: ver toda la placa. En la pestaña «Capas» (a la izquierda) mostrás u ocultás fotos, componentes "
            "por montaje o por tipo, pines, números, nodos en pines, referencias, conexiones y el «Símbolo» que se "
            "dibuja dentro del cuerpo de resistencias, capacitores, inductores, diodos, LEDs, transistores, MOSFET y "
            "pulsadores (en los de 4 patas, 1-4 es un lado y 2-3 el otro) "
            "(doble clic en un tipo: ver solo ese). Con el menú «Vista» de arriba mostrás u ocultás cada bloque "
            "(barra de herramientas, listas, miniaturas, componente seleccionado, nodos, columnas de Imágenes, barra "
            "de estado); lo que ocultes queda así al volver a abrir. La escala calibrada es de todo el proyecto: "
            "no se pierde al deshacer."
            "<h3>3 · Netlist</h3>"
            "Revisá los avisos (pines sin nodo, nodos con una sola conexión…) y exportá a KiCad, Protel, SPICE, "
            "CSV, texto o JSON, y la lista de materiales."
            "<h3>4 · Esquemático</h3>"
            "Cada componente aparece con su símbolo de KiCad (o un bloque genérico de N patitas). Las líneas "
            "<span style='color:#A020F0'>violetas</span> muestran lo que falta unir según la placa: cableá con "
            "«Cable» (W) o haciendo clic en la punta de un pin, o poné etiquetas de nodo (L); «Alimentaciones "
            "automáticas» pone GND, VCC, 5V… Si los pines del símbolo no coinciden con los de la placa usá "
            "«Asignar pines…» (en transistores elegís el orden de patas, ej. E-B-C). Los errores (nodos distintos "
            "unidos) se marcan en rojo. Exportá a KiCad (.kicad_sch), PDF, PNG o SVG.<br>Manejo como en KiCad: "
            "rueda = zoom donde está el mouse, Ctrl/Shift + rueda = desplazar, botón del medio o derecho "
            "arrastrando = mover la vista. Clic selecciona (Shift agrega, Ctrl invierte); arrastrar en vacío hacia "
            "la derecha elige lo que entra completo y hacia la izquierda lo que toca. Arrastrá lo elegido para "
            "moverlo (o M), R gira, X/Y espejan, Ctrl+C/X/V/D copian, cortan, pegan y duplican. Como en KiCad, "
            "los cables solo se unen por sus puntas: cruzar o pasar sobre un pin no une; terminar un cable en "
            "medio de otro pone un punto de unión."
            "<h3>Mouse</h3>Rueda: zoom en el mouse · botón del medio o arrastrar en un lugar vacío: mover la vista."))


DARK = {
    QPalette.Window: "#24272c", QPalette.WindowText: "#e6e6e6", QPalette.Base: "#1c1e22",
    QPalette.AlternateBase: "#262a30", QPalette.ToolTipBase: "#2c3036", QPalette.ToolTipText: "#e6e6e6",
    QPalette.Text: "#e6e6e6", QPalette.Button: "#30343a", QPalette.ButtonText: "#e6e6e6",
    QPalette.Highlight: "#2f7dd1", QPalette.HighlightedText: "#ffffff", QPalette.Link: "#4FC3F7",
    QPalette.PlaceholderText: "#8a8f98",
}


def use_ui_font():
    """La interfaz dibuja textos con «Segoe UI» (Windows). En Linux / macOS se reemplaza por la fuente del
    sistema para que todo se vea igual de prolijo."""
    from PySide6.QtGui import QFont, QFontDatabase
    if "Segoe UI" in QFontDatabase.families():
        return
    for fam in ("Noto Sans", "DejaVu Sans", "Cantarell", "Ubuntu", "Helvetica Neue", "Arial",
                QApplication.font().family()):
        if fam in QFontDatabase.families():
            QFont.insertSubstitution("Segoe UI", fam)
            return


def main():
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    app.setApplicationName(APP)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("revpcb")            # Linux: asocia la ventana con revpcb.desktop (ícono en el panel)
    app.setWindowIcon(QIcon(resource("revpcb.png") if os.path.exists(resource("revpcb.png"))
                            else resource("revpcb.ico")))
    use_ui_font()
    app.setStyle("Fusion")
    pal = QPalette()
    for role, col in DARK.items():
        pal.setColor(role, QColor(col))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor("#6b6f76"))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#6b6f76"))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor("#6b6f76"))
    app.setPalette(pal)
    app.setStyleSheet("QTabBar::tab{padding:7px 4px;} QTabBar::tab:selected{color:#4FC3F7; font-weight:bold;}"
                      "QGroupBox{font-weight:bold; margin-top:8px;} "
                      "QGroupBox::title{subcontrol-origin:margin; left:6px; padding:0 3px;}")
    win = MainWindow()
    win.showMaximized()
    if os.environ.get("REVPCB_SMOKE"):
        smoke_test(app, win)
    if len(sys.argv) > 1 and sys.argv[1].lower().endswith(EXT):
        win.open_project(sys.argv[1])
    sys.exit(app.exec())


def smoke_test(app, win):
    """Prueba del ejecutable ya compilado (la usa la compilación automática): abre el proyecto, recorre las
    cuatro etapas y sale. Código de salida 0 = bien; el resultado queda también en REVPCB_SMOKE (si es un archivo)."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox as MB

    # sin ventanas que esperen un clic
    for name in ("critical", "warning", "information", "question"):
        setattr(MB, name, staticmethod(lambda *a, **k: MB.StandardButton.Ok))
    steps = []

    def finish():
        m = app.activeModalWidget()
        if m is not None:           # un diálogo que quedó abierto = algo salió mal
            steps.append(f"dialogo abierto: {m.windowTitle()!r}")
            m.close()
        try:
            for i in range(win.tabs.count()):
                win.tabs.setCurrentIndex(i)
                app.processEvents()
            p = win.project or {}
            steps.append(f"version {__version__}")
            steps.append(f"componentes {len(p.get('components', []))}")
            steps.append(f"nodos {len(p.get('nets', []))}")
            steps.append(f"simbolos {len(p.get('schematic', {}).get('placed', {}))}")
            fotos = [s for s in ("top", "bottom") if win.processed(s) is not None]
            steps.append(f"fotos {len(fotos)}")
            ok = bool(win.path) and bool(fotos)
        except Exception as e:      # noqa: BLE001
            steps.append(f"error {e!r}")
            ok = False
        steps.append("OK" if ok else "FALLA")
        out = os.environ["REVPCB_SMOKE"]
        if out not in ("1", "true"):
            with open(out, "w", encoding="utf-8") as f:
                f.write("\n".join(steps) + "\n")
        print(" | ".join(steps), flush=True)
        app.exit(0 if ok else 3)

    QTimer.singleShot(4000, finish)
