"""«Colocar componente» del módulo 2: reemplaza al diálogo de agregar.

Son dos piezas: una ventana aparte (tipo, datos, encapsulado y disposición), que aparece con «+ Componente» y se
puede cerrar sin dejar de colocar, y una ventanita flotante sobre la foto con las medidas que se ajustan en vivo
(paso, separación, tamaño de los pines…). Recuerda lo último elegido. La rueda del mouse sobre la placa ajusta el
valor marcado con ◉, así se va calzando a ojo sobre la foto.
"""
import copy

from PySide6.QtCore import QObject, QPoint, QSettings, Qt, Signal
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDialog, QDoubleSpinBox, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QPushButton, QRadioButton, QSpinBox, QVBoxLayout,
                               QWidget)

from . import model as M
from . import packages as P

FIXED_N = {"two": 2, "three": 3, "sot23": 3}
N_STEP = {"quad": 4, "dual": 2, "header2": 2}

# (clave, texto) de los valores que se pueden ajustar con la rueda
ROWS = (("n", "Cantidad de pines"), ("rows", "Filas"), ("cols", "Columnas"), ("pitch", "Paso entre pines"),
        ("span", "Separación"), ("size", "Tamaño del pin"), ("padlong", "Largo del pad"),
        ("body", "Ancho del cuerpo"), ("scale", "Escala (todo junto)"), ("angle", "Giro"))
LENGTHS = ("pitch", "span", "size", "padlong", "body")


def default_gen(k):
    """Medidas iniciales (k = px por mm, real o estimado)."""
    return {"tpl": "free", "pkg": "", "n": 2, "cols": 4, "rows": 2, "order": "rows", "pitch": 2.54 * k,
            "span": 7.62 * k, "size": 1.6 * k, "pad": None, "body": None, "pins": None}


class FloatBox(QFrame):
    """Ventanita flotante sobre la foto; se arrastra desde el título."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("placeFloat")
        self.setStyleSheet("#placeFloat{background:rgba(30,33,38,236); border:1px solid #5a6270; border-radius:5px}"
                           "QLabel{background:transparent}")
        self._drag = None
        self.moved = False

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.position().y() < 26:
            self._drag = e.globalPosition().toPoint() - self.pos()
            self.setCursor(Qt.SizeAllCursor)
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._drag is not None:
            p = e.globalPosition().toPoint() - self._drag
            par = self.parentWidget().rect()
            p.setX(max(0, min(p.x(), par.width() - 40)))
            p.setY(max(0, min(p.y(), par.height() - 24)))
            self.move(p)
            self.moved = True
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.unsetCursor()
            QSettings().setValue("board/place_float", self.pos())
        super().mouseReleaseEvent(e)

    def wheelEvent(self, e):
        e.accept()          # la rueda sobre la ventanita no hace zoom en la placa


class PlaceWindow(QDialog):
    def closeEvent(self, e):
        QSettings().setValue("board/place_win", self.saveGeometry())
        super().closeEvent(e)

    def hideEvent(self, e):
        QSettings().setValue("board/place_win", self.saveGeometry())
        super().hideEvent(e)
        # que los atajos (Ctrl+C, R, Esc…) vuelvan a la ventana principal
        top = self.parentWidget().window() if self.parentWidget() else None
        if top is not None and top.isVisible():
            top.activateWindow()
            view = getattr(self.parentWidget(), "view", None)
            if view is not None:
                view.setFocus()


class PlacePanel(QObject):
    changed = Signal()       # cambió algo: rearmar el fantasma / el componente
    finished = Signal()      # «Listo»
    place = Signal()         # «Colocar»: agregar el componente donde quedó
    calibrate = Signal()

    def __init__(self, tab, host):
        """host: la vista de la placa, sobre la que flota la ventanita de medidas."""
        super().__init__(tab)
        self.tab = tab
        self.mode = "place"          # place · free · calib · edit
        self.gen = default_gen(10)
        self.info = {"kind": "Resistencia", "ref": "R1", "value": "", "name": "", "side": "TH", "angle": 0.0}
        self._loading = False
        self._shown = False

        # ============ ventana aparte: tipo, datos, encapsulado, disposición
        self.win = PlaceWindow(tab, Qt.Tool)
        self.win.setWindowTitle("Colocar componente")
        self.win.setAttribute(Qt.WA_ShowWithoutActivating)
        self.win.setMinimumWidth(380)
        lay = QVBoxLayout(self.win)
        lay.setContentsMargins(8, 6, 8, 8)
        self.data_box = QWidget()
        form = QFormLayout(self.data_box)
        form.setContentsMargins(0, 0, 0, 0)
        self.kind = QComboBox()
        self.kind.setMaxVisibleItems(28)
        for cat, names in M.KIND_GROUPS:
            self.kind.addItem(f"── {cat} ──")
            self.kind.model().item(self.kind.count() - 1).setEnabled(False)
            for k in (k for k in M.KINDS if k[0] in names):
                self.kind.addItem(f"{k[0]} ({k[1]})", k[0])
        self.ref = QLineEdit()
        self.value = QLineEdit()
        self.value.setPlaceholderText("10k, 100nF… (se repite en los siguientes)")
        self.name = QLineEdit()
        self.name.setPlaceholderText("LM358, BC547… (opcional)")
        self.side = QComboBox()
        for k, txt in M.SIDES:
            self.side.addItem(txt, k)
        form.addRow("Tipo:", self.kind)
        form.addRow("Referencia:", self.ref)
        form.addRow("Valor:", self.value)
        form.addRow("Modelo:", self.name)
        form.addRow("Montaje:", self.side)
        lay.addWidget(self.data_box)
        form2 = QFormLayout()
        form2.setContentsMargins(0, 0, 0, 0)
        self.pkg = QComboBox()
        self.pkg.setMaxVisibleItems(30)
        self.pkg.setToolTip("Encapsulado genérico con medidas estándar: pads, cuerpo y paso")
        self.tpl = QComboBox()
        self.tpl_items()
        self.order = QComboBox()
        self.order.addItem("Numeración por filas (1, 2, 3… a lo ancho)", "rows")
        self.order.addItem("Numeración por columnas (1 arriba, 2 abajo…)", "cols")
        form2.addRow("Encapsulado:", self.pkg)
        form2.addRow("Disposición:", self.tpl)
        self.order_lbl = QLabel("Numeración:")
        form2.addRow(self.order_lbl, self.order)
        lay.addLayout(form2)
        self.info_lbl = QLabel()
        self.info_lbl.setWordWrap(True)
        self.info_lbl.setStyleSheet("color:#999")
        lay.addWidget(self.info_lbl)

        # ============ ventanita flotante sobre la foto: medidas con ◉ para la rueda
        self.float = FloatBox(host)
        self.float.hide()
        f = self.float.font()                 # letra más chica: que no se corten los textos
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.86))
        self.float.setFont(f)
        fl = QVBoxLayout(self.float)
        fl.setContentsMargins(8, 4, 8, 6)
        fl.setSpacing(3)
        self.title = QLabel()
        self.title.setStyleSheet("color:#fff; font-weight:bold")
        self.title.setToolTip("Arrastrá desde acá para mover la ventanita")
        self.title.setCursor(Qt.SizeAllCursor)
        fl.addWidget(self.title)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setVerticalSpacing(1)
        self.radios = QButtonGroup(self)
        self.r_zoom = QRadioButton("Rueda = zoom")
        self.r_zoom.setChecked(True)
        self.radios.addButton(self.r_zoom)
        grid.addWidget(QLabel("<span style='color:#999'>◉ = qué cambia la rueda:</span>"), 0, 0, 1, 2)
        grid.addWidget(self.r_zoom, 0, 2)
        self.rad, self.lbl, self.spin = {}, {}, {}
        for i, (key, txt) in enumerate(ROWS, 1):
            r = QRadioButton()
            r.setToolTip("Marcalo y usá la rueda del mouse sobre la placa para cambiar este valor")
            self.radios.addButton(r)
            lb = QLabel(txt + ":")
            lb.setStyleSheet("color:#ddd")
            if key in ("n", "rows", "cols"):
                sp = QSpinBox()
                sp.setRange(1, 1024)
            elif key == "scale":
                sp = QLabel()
                sp.setStyleSheet("color:#bbb")
            else:
                sp = QDoubleSpinBox()
                sp.setKeyboardTracking(False)
                if key == "angle":
                    sp.setRange(-360, 360)
                    sp.setDecimals(1)
                    sp.setSuffix(" °")
                    sp.setSingleStep(5)
                else:
                    sp.setRange(0.01, 100000)
            grid.addWidget(r, i, 0)
            grid.addWidget(lb, i, 1)
            grid.addWidget(sp, i, 2)
            self.rad[key], self.lbl[key], self.spin[key] = r, lb, sp
            if key == "scale":
                box = QHBoxLayout()
                self.scale_btns = []
                for t, s in (("−", -1), ("+", 1)):
                    b = QPushButton(t)
                    b.setFixedWidth(26)
                    b.clicked.connect(lambda _=False, s=s: self.adjust("scale", s))
                    box.addWidget(b)
                    self.scale_btns.append(b)
                grid.addLayout(box, i, 3)
            else:
                sp.valueChanged.connect(lambda _v, k=key: self.on_field(k))
        n = grid.rowCount()
        self.shape_lbl = QLabel("Forma del pad:")
        self.shape_lbl.setStyleSheet("color:#ddd")
        self.shape = QComboBox()
        for k, txt in (("round", "Redondo"), ("rect", "Cuadrado / rectangular"), ("oval", "Ovalado")):
            self.shape.addItem(txt, k)
        self.shape.setToolTip("Forma de los pads (el pin 1 se marca siempre cuadrado)")
        grid.addWidget(self.shape_lbl, n, 1)
        grid.addWidget(self.shape, n, 2, 1, 2)
        grid.setColumnStretch(2, 1)
        fl.addLayout(grid)
        self.body_lbl = QLabel()
        self.body_lbl.setStyleSheet("color:#FFEB3B")
        fl.addWidget(self.body_lbl)
        self.hint_lbl = QLabel()              # sin teclas a la vista (están en los tooltips y el clic derecho)
        self.hint_lbl.setStyleSheet("color:#999")
        self.hint_lbl.hide()
        fl.addWidget(self.hint_lbl)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.b_win = QPushButton("Tipo y encapsulado…")
        self.b_win.setToolTip("Abre la ventana con el tipo, los datos, el encapsulado y la disposición")
        self.b_win.clicked.connect(lambda: self.show_window(True))
        self.b_place = QPushButton("Colocar")
        self.b_place.setStyleSheet("font-weight:bold")
        self.b_place.setToolTip("Agrega el componente donde quedó y sigue con otro igual (Enter o doble clic)")
        self.b_place.clicked.connect(self.place.emit)
        self.b_cal = QPushButton("Calibrar")
        self.b_cal.setToolTip("Fija los px/mm de toda la placa con el tamaño actual (Enter)")
        self.b_cal.setStyleSheet("font-weight:bold")
        self.b_ok = QPushButton("Listo")
        self.b_cancel = QPushButton("Cancelar")
        self.b_cancel.setToolTip("Esc")
        for b in (self.b_win, self.b_place, self.b_cal, self.b_ok, self.b_cancel):
            row.addWidget(b)
        fl.addLayout(row)

        self.kind.currentIndexChanged.connect(self.on_kind)
        self.pkg.currentIndexChanged.connect(self.on_pkg)
        self.tpl.currentIndexChanged.connect(self.on_tpl)
        self.order.currentIndexChanged.connect(self.on_order)
        self.shape.currentIndexChanged.connect(self.on_shape)
        self.side.currentIndexChanged.connect(self.on_data)
        for w in (self.ref, self.value, self.name):
            w.editingFinished.connect(self.on_data)
        self.b_cal.clicked.connect(self.calibrate.emit)
        self.b_ok.clicked.connect(self.finished.emit)
        self.b_cancel.clicked.connect(lambda: self.tab.set_tool("select"))

    # ------------------------------------------------------------ mostrar / ocultar
    def isVisible(self):
        return self._shown

    def setVisible(self, on):
        self._shown = bool(on)
        if on:
            self.place_float()
            self.float.show()
            self.float.raise_()
        else:
            self.float.hide()
            self.win.hide()

    def hide(self):
        self.setVisible(False)

    def show(self):
        self.setVisible(True)

    def place_float(self):
        self.float.adjustSize()
        host = self.float.parentWidget()
        pos = QSettings().value("board/place_float")
        if not isinstance(pos, QPoint):
            pos = QPoint(12, 36)
        x = max(0, min(pos.x(), host.width() - self.float.width()))
        y = max(0, min(pos.y(), host.height() - self.float.height()))
        self.float.move(x, y)

    def show_window(self, on=True):
        if not on:
            self.win.hide()
            return
        first = not self.win.isVisible()
        if first:
            geo = QSettings().value("board/place_win")
            if not (geo and self.win.restoreGeometry(geo)):
                self.win.adjustSize()
                top = self.tab.window()
                fr = top.frameGeometry()
                self.win.move(fr.right() - self.win.width() - 30, fr.top() + 110)
        self.win.show()
        self.win.raise_()

    # ------------------------------------------------------------ carga
    def tpl_items(self, with_pkg=False):
        self.tpl.blockSignals(True)
        self.tpl.clear()
        for k, txt in M.TEMPLATES:
            if k == "free":
                txt += "  ← recomendado sin calibrar" if not self.tab.app.px_per_mm() else ""
            self.tpl.addItem(txt, k)
        if with_pkg:
            self.tpl.addItem("Según el encapsulado (pads fijos)", "pkg")
        self.tpl.blockSignals(False)

    def pkg_items(self):
        kind = self.info.get("kind", "")
        sug = P.packages_for_kind(kind)
        self.pkg.blockSignals(True)
        self.pkg.clear()
        self.pkg.addItem("(medidas a mano)", "")

        def header(txt):
            self.pkg.addItem(f"── {txt} ──")
            self.pkg.model().item(self.pkg.count() - 1).setEnabled(False)
        if sug and self.mode != "calib":
            header(f"Sugeridos para {kind}")
            for n in sug:
                self.pkg.addItem(n, n)
        for cat, names in P.GROUPS:
            header(cat)
            for n in names:
                d = P.BY_NAME[n]
                self.pkg.addItem(f"{n}" + (f"   ({d['desc']})" if d["desc"] else ""), n)
        i = self.pkg.findData(self.gen.get("pkg") or "")
        self.pkg.setCurrentIndex(max(0, i))
        self.pkg.blockSignals(False)

    def unit(self):
        """px por unidad mostrada (mm si hay escala o al calibrar; si no, px)."""
        if self.mode == "calib":
            return self.gen.get("k") or 1.0
        return self.tab.app.px_per_mm() or 1.0

    def open(self, mode, gen, info):
        if mode == "calib" or self.mode == "calib":
            self.r_zoom.setChecked(True)      # al calibrar, primero se navega: la rueda hace zoom
        self.mode = mode
        self.gen = copy.deepcopy(gen)
        self.info = dict(self.info, **info)
        self.tpl_items(with_pkg=self.gen.get("tpl") == "pkg")
        self.load()

    def load(self):
        self._loading = True
        mode, g = self.mode, self.gen
        title = {"place": "Colocar componente", "free": "Colocar componente — pines libres",
                 "calib": "Calibrar la escala con un encapsulado",
                 "edit": f"Medidas de {self.info.get('ref', '')}"}[mode]
        self.win.setWindowTitle(title)
        self.title.setText("⠿ " + (title if mode != "place" else f"Colocar {self.info.get('ref', '')}"))
        self.data_box.setVisible(mode in ("place", "free"))
        if mode in ("place", "free"):
            self.kind.blockSignals(True)
            self.kind.setCurrentIndex(max(1, self.kind.findData(self.info.get("kind"))))
            self.kind.blockSignals(False)
            for w, k in ((self.ref, "ref"), (self.value, "value"), (self.name, "name")):
                w.blockSignals(True)
                w.setText(self.info.get(k, ""))
                w.blockSignals(False)
            self.side.blockSignals(True)
            self.side.setCurrentIndex(max(0, self.side.findData(self.info.get("side", "TH"))))
            self.side.blockSignals(False)
        if g.get("tpl") == "pkg" and self.tpl.findData("pkg") < 0:
            self.tpl_items(with_pkg=True)
        self.pkg_items()
        self.tpl.blockSignals(True)
        self.tpl.setCurrentIndex(max(0, self.tpl.findData(g.get("tpl"))))
        self.tpl.blockSignals(False)
        self.tpl.setEnabled(mode != "calib")
        tpl = g.get("tpl")
        mm = bool(self.tab.app.px_per_mm()) or mode == "calib"
        u = self.unit()
        vis = {
            "n": tpl in ("sip", "header2", "dual", "quad", "grid"),
            "rows": tpl == "matrix", "cols": tpl in ("grid", "matrix"),
            "pitch": tpl in ("three", "sot23", "sip", "header2", "dual", "quad", "grid", "matrix"),
            "span": tpl in ("two", "sot23", "header2", "dual", "quad", "matrix"),
            "size": True, "padlong": bool(g.get("pad")) and tpl != "free",
            "body": bool(g.get("body")) and tpl != "free",
            "scale": tpl != "free", "angle": tpl != "free",
        }
        self.lbl["pitch"].setText("Paso en X (columnas):" if tpl == "matrix" else "Paso entre pines:")
        self.lbl["span"].setText({"two": "Distancia entre los 2 pines:", "dual": "Distancia entre filas:",
                                  "header2": "Distancia entre filas:", "sot23": "Distancia entre filas:",
                                  "quad": "Distancia entre lados:", "matrix": "Paso en Y (filas):"}
                                 .get(tpl, "Separación:"))
        pad = g.get("pad") or ((g.get("pins") or [[0, 0, 0, 0, 0, None]])[0][3:] if g.get("pins") else None)
        show_shape = bool(pad) and tpl != "free" and mode != "calib"
        self.shape.setVisible(show_shape)
        self.shape_lbl.setVisible(show_shape)
        if pad:
            self.shape.blockSignals(True)
            self.shape.setCurrentIndex(max(0, self.shape.findData(pad[2])))
            self.shape.blockSignals(False)
        self.order.setVisible(tpl == "matrix")
        self.order_lbl.setVisible(tpl == "matrix")
        self.order.blockSignals(True)
        self.order.setCurrentIndex(max(0, self.order.findData(g.get("order", "rows"))))
        self.order.blockSignals(False)
        locked = mode == "calib"
        for key, _ in ROWS:
            show = vis[key]
            for w in (self.rad[key], self.lbl[key], self.spin[key]) + (
                    tuple(self.scale_btns) if key == "scale" else ()):
                w.setVisible(show)
            if not show and self.rad[key].isChecked():
                self.r_zoom.setChecked(True)
            if key in ("scale", "angle"):
                continue
            sp = self.spin[key]
            sp.blockSignals(True)
            if key in LENGTHS:
                sp.setDecimals(2 if mm else 1)
                sp.setSuffix(" mm" if mm else " px")
                sp.setSingleStep(0.05 if mm else 1)
                v = {"padlong": P.pad_long(g) or 0,
                     "body": (P.body_size(g) or (0, 0))[0]}.get(key, g.get(key) or 0)
                sp.setValue(v / u)
            else:
                sp.setValue(int(g.get(key) or 1))
            fixed_n = key == "n" and P.BY_NAME.get(g.get("pkg") or "", {}).get("n")
            sp.setEnabled(not locked and not fixed_n and not (key == "n" and tpl in FIXED_N))
            self.rad[key].setEnabled(sp.isEnabled())
            sp.blockSignals(False)
        ang = self.spin["angle"]
        ang.blockSignals(True)
        ang.setValue(self.info.get("angle", 0.0))
        ang.blockSignals(False)
        if locked and not (self.rad["scale"].isChecked() or self.rad["angle"].isChecked()):
            self.r_zoom.setChecked(True)
        k = g.get("k")
        ppm = self.tab.app.px_per_mm()
        if mode == "calib":
            self.spin["scale"].setText(f"{k:.2f} px/mm" if k else "—")
        elif k and ppm:
            self.spin["scale"].setText(f"× {k / ppm:.3f} del estándar")
        else:
            self.spin["scale"].setText("—")
        self.b_cal.setVisible(mode == "calib")
        self.b_place.setVisible(mode == "place")
        self.b_ok.setVisible(mode == "edit")
        self.b_cancel.setVisible(mode != "edit")
        self.b_win.setText("Encapsulado…" if mode in ("calib", "edit") else "Tipo y encapsulado…")
        self.update_info()
        self._loading = False
        if self._shown:
            self.place_float()

    def update_info(self):
        mode, g = self.mode, self.gen
        ppm = self.tab.app.px_per_mm()
        if mode == "calib":
            d = P.BY_NAME.get(g.get("pkg") or "")
            txt = ("Es sólo una referencia para la escala: no agrega ningún componente.<br>"
                   "<b>1.</b> Elegí un encapsulado que haya en la placa · <b>2.</b> andá hasta uno real (rueda: zoom, "
                   "arrastrar: mover la vista) y hacé clic encima · <b>3.</b> marcá ◉ Escala en la ventanita y "
                   "ajustá con la rueda (◉ Giro, Shift + rueda o R: girar) hasta que calcen los pads y el cuerpo · "
                   "<b>4.</b> «Calibrar» (o Enter): se fijan los px/mm de toda la placa.")
            if d:
                txt += f"<br>{d['name']}: medidas estándar{', ' + d['desc'] if d['desc'] else ''}."
            if not d:
                txt = "<span style='color:#FFB74D'>Elegí un encapsulado de la lista para calibrar.</span>"
        elif mode == "free":
            txt = ("Clic sobre cada pin en orden (1, 2, 3…); Enter, Esc o clic derecho termina. El tamaño del pin "
                   "se mantiene para el próximo.")
        elif mode == "edit":
            txt = "Los cambios se ven en vivo. Marcá ◉ un valor y usá la rueda sobre la placa para ajustarlo."
        else:
            txt = ("Clic: ubicar · Shift + clic: ubicar y seguir con otro igual · R gira 90° · Ctrl + rueda: "
                   "escala · Shift + rueda: giro · Esc cancela.")
            if not ppm:
                txt += "<br><span style='color:#FFB74D'>Sin escala: medidas en píxeles. «Calibrar» → con un " \
                       "encapsulado, para trabajar en mm.</span>"
        self.info_lbl.setText(txt)
        self.hint_lbl.setText({"calib": "◉ Escala + rueda: tamaño · Ctrl + rueda: tamaño · Shift + rueda: giro",
                               "free": "Clic: pin · Ctrl + rueda: tamaño · Enter / Esc: terminar",
                               "edit": "Cambios en vivo · Listo o Esc para terminar"}
                              .get(mode, "Clic: dejarlo · ◉ + rueda: ajustar · Enter: colocar"))
        self.body_lbl.setText(self.body_text())
        self.body_lbl.setVisible(bool(self.body_lbl.text()))

    def body_text(self):
        """Medidas del cuerpo del encapsulado, para ver que calza en la foto."""
        g = self.gen
        if self.mode == "free" or not g.get("body"):
            return ""
        br = P.body_rect(g, P.template_local(g))
        if not br:
            return ""
        _, _, w, h, shape = br
        u = self.unit()
        mm = bool(self.tab.app.px_per_mm()) or self.mode == "calib"
        un = "mm" if mm else "px"
        f = (lambda v: f"{v / u:.2f}".replace(".", ",")) if mm else (lambda v: f"{v:.0f}")
        if shape == "round" and abs(w - h) < 1e-6:
            return f"Cuerpo: Ø {f(w)} {un}"
        return f"Cuerpo: {f(w)} × {f(h)} {un}"

    # ------------------------------------------------------------ cambios
    def emit(self):
        if not self._loading:
            self.changed.emit()

    def on_kind(self):
        if self._loading:
            return
        kind = self.kind.currentData()
        if not kind:
            return
        self.info["kind"] = kind
        prefix = next((k[1] for k in M.KINDS if k[0] == kind), "X")
        self.info["ref"] = M.next_ref(self.tab.project, prefix)
        self.ref.setText(self.info["ref"])
        one = {M.VIA: "Vía 0,4 / 0,8 mm", "Punto de prueba": "Punto de prueba Ø1,5 mm"}.get(kind)
        if one and self.mode in ("place", "free") and (self.gen.get("pkg") or "") not in P.packages_for_kind(kind):
            self.gen = P.gen_from_package(one, self.base_k())       # un solo pad
            self.tpl_items(with_pkg=False)
            self.load()
        elif kind == M.CONN_MATRIX and self.gen.get("tpl") != "matrix" and self.mode in ("place", "free"):
            # el conector es una matriz: arrancar con la última que usaste
            g, _ = self.tab.last_matrix()
            self.gen = copy.deepcopy(g)
            self.tpl_items(with_pkg=False)
            self.load()
        self.pkg_items()
        self.emit()

    def on_data(self):
        if self._loading:
            return
        self.info.update(ref=self.ref.text().strip() or self.info.get("ref", "X?"), value=self.value.text().strip(),
                         name=self.name.text().strip(), side=self.side.currentData())
        self.emit()

    def base_k(self):
        return self.gen.get("k") if self.mode == "calib" and self.gen.get("k") else (
            self.tab.app.px_per_mm() or self.tab.guess_ppm())

    def on_pkg(self):
        if self._loading:
            return
        name = self.pkg.currentData()
        if name is None:
            return
        g = self.gen
        if name:
            new = P.gen_from_package(name, self.base_k(), n=g.get("n"), cols=g.get("cols"), rows=g.get("rows"))
            self.gen = new
            if self.mode in ("place", "free") and not self.info.get("kind_locked"):
                d = P.BY_NAME[name]
                if d["kinds"] and self.info.get("kind") not in d["kinds"]:
                    self.info["kind"] = d["kinds"][0]
                    prefix = next((k[1] for k in M.KINDS if k[0] == d["kinds"][0]), "X")
                    self.info["ref"] = M.next_ref(self.tab.project, prefix)
        else:
            g["pkg"] = ""
            g.pop("k", None)
        self.tpl_items(with_pkg=self.gen.get("tpl") == "pkg")
        self.load()
        self.emit()

    def on_tpl(self):
        if self._loading:
            return
        tpl = self.tpl.currentData()
        g = self.gen
        g["tpl"] = tpl
        g["pkg"] = ""
        g.pop("k", None)
        if tpl in FIXED_N:
            g["n"] = FIXED_N[tpl]
        elif tpl == "quad" and (g.get("n") or 0) < 8:
            g["n"] = 44
        elif tpl in ("dual", "header2") and (g.get("n") or 0) % 2:
            g["n"] = (g.get("n") or 1) + 1
        if not g.get("pitch"):
            g["pitch"] = g.get("span") or g.get("size", 10) * 1.6
        if not g.get("span"):
            g["span"] = g["pitch"] * 3
        if tpl != "pkg":
            g["pins"] = None
        if tpl in ("free",):
            g["body"] = None
        self.load()
        self.emit()

    def on_shape(self):
        if self._loading:
            return
        g = self.gen
        shp = self.shape.currentData()
        if g.get("pad"):
            w, h, _ = g["pad"]
            if shp == "round" and abs(w - h) > 1e-9:      # redondo: un círculo
                w = h = min(w, h)
            g["pad"] = [w, h, shp]
        if g.get("pins"):
            g["pins"] = [[n, x, y, w, h, shp] for n, x, y, w, h, _ in g["pins"]]
        self.emit()

    def on_order(self):
        if self._loading:
            return
        self.gen["order"] = self.order.currentData()
        self.emit()

    def on_field(self, key):
        if self._loading:
            return
        sp = self.spin[key]
        if key == "angle":
            self.info["angle"] = sp.value()
        elif key in LENGTHS:
            v = sp.value() * self.unit()
            if key == "size":
                self.gen = P.set_size(self.gen, v)
            elif key == "padlong":
                self.gen = P.set_pad_long(self.gen, v)
            elif key == "body":
                self.gen = P.set_body_w(self.gen, v)
            else:
                self.gen[key] = v
        else:
            self.gen[key] = int(sp.value())
        self.body_lbl.setText(self.body_text())
        self.emit()

    def target(self):
        for key, r in self.rad.items():
            if r.isChecked() and r.isVisible() and r.isEnabled():
                return key
        return None

    def adjust(self, key, steps):
        """Cambia un valor por pasos de la rueda (1 paso = una muesca)."""
        g = self.gen
        if key == "scale":
            self.gen = P.scale_gen(g, 1.015 ** steps)
        elif key == "angle":
            self.info["angle"] = round((self.info.get("angle", 0.0) + steps) % 360, 3)
        elif key == "n":
            tpl = g.get("tpl")
            g["n"] = max(N_STEP.get(tpl, 1), int(g.get("n") or 1) + N_STEP.get(tpl, 1) * (1 if steps > 0 else -1))
        elif key in ("rows", "cols"):
            g[key] = max(1, int(g.get(key) or 1) + (1 if steps > 0 else -1))
        elif key == "size":
            self.gen = P.set_size(g, (P.pad_size(g) or g.get("size") or 10) * 1.03 ** steps)
        elif key == "padlong":
            self.gen = P.set_pad_long(g, (P.pad_long(g) or 10) * 1.03 ** steps)
        elif key == "body":
            self.gen = P.scale_body(g, 1.02 ** steps)
        elif key in ("pitch", "span"):
            g[key] = (g.get(key) or 10) * 1.02 ** steps
        else:
            return
        self.load()
        self.emit()
