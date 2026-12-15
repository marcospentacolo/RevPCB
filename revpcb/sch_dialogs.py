"""Diálogos del esquemático: buscador de símbolos de KiCad y asignación de pines símbolo ↔ placa."""
import itertools

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QDialogButtonBox, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QListWidget, QListWidgetItem, QPushButton, QSplitter, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from . import kicad as K
from . import model as M
from . import schematic as S
from .sch_draw import C, paint_symbol


# ===================================================================== diálogos

class SymbolPreview(QWidget):
    def __init__(self):
        super().__init__()
        self.sym = None
        self.setMinimumSize(260, 220)

    def set_symbol(self, sym):
        self.sym = sym
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(C["paper"]))
        s = self.sym
        if s is None:
            p.setPen(QColor("#777"))
            p.drawText(self.rect(), Qt.AlignCenter, "Elegí un símbolo de la lista")
            return
        units = S.unit_list(s)[:4]
        boxes = [s.bbox(u) for u in units]
        tw = sum(b[2] - b[0] for b in boxes) + 6 * (len(boxes) - 1)
        th = max(b[3] - b[1] for b in boxes)
        sc = min((self.width() - 30) / max(tw, 1), (self.height() - 40) / max(th, 1), 14)
        x = (self.width() - tw * sc) / 2
        for u, b in zip(units, boxes):
            p.save()
            p.translate(x - b[0] * sc, self.height() / 2 - (b[1] + b[3]) / 2 * sc)
            p.scale(sc, sc)
            paint_symbol(p, s, u, s.ref_prefix + (s.unit_letter(u) if s.units > 1 else ""), s.value)
            p.restore()
            x += (b[2] - b[0] + 6) * sc
        p.setPen(QColor("#555"))
        p.drawText(QRectF(6, self.height() - 20, self.width() - 12, 18), Qt.AlignLeft,
                   f"{s.lib_id} · {s.pin_count()} pines" + (f" · {s.units} unidades" if s.units > 1 else ""))


class SymbolDialog(QDialog):
    """Buscador de símbolos en todas las bibliotecas de KiCad."""

    def __init__(self, parent, comp, current):
        super().__init__(parent)
        self.setWindowTitle(f"Símbolo para {comp['ref']}")
        self.resize(900, 560)
        self.comp, self.chosen = comp, None
        lay = QVBoxLayout(self)
        n = len(comp["pins"])
        lay.addWidget(QLabel(f"<b>{comp['ref']}</b> {comp['name'] or ''} {comp['value'] or ''} · "
                             f"{n} pines en la placa · símbolo actual: <i>{current or 'bloque genérico'}</i>"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar: nombre, descripción o palabra clave (ej.: LM358, opamp, BC547, "
                                       "regulador, PIC16F877…)")
        lay.addWidget(self.search)
        sp = QSplitter(Qt.Horizontal)
        self.list = QListWidget()
        self.preview = SymbolPreview()
        sp.addWidget(self.list)
        sp.addWidget(self.preview)
        sp.setSizes([520, 360])
        lay.addWidget(sp, 1)
        self.info = QLabel()
        self.info.setStyleSheet("color:#999")
        lay.addWidget(self.info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        gen = bb.addButton("Usar bloque genérico", QDialogButtonBox.ActionRole)
        gen.clicked.connect(self.use_generic)
        bb.accepted.connect(self.ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(220)
        self.timer.timeout.connect(self.do_search)
        self.search.textChanged.connect(lambda _: self.timer.start())
        self.list.currentItemChanged.connect(self.on_item)
        self.list.itemDoubleClicked.connect(lambda _: self.ok())
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            K.LIBS.index()
        finally:
            QApplication.restoreOverrideCursor()
        guess = comp["name"] or (current.split(":")[-1] if current else "")
        self.search.setText(guess)
        self.do_search()

    def do_search(self):
        n = len(self.comp["pins"])
        res = K.LIBS.search(self.search.text(), pins=n)
        self.list.clear()
        for lib_id, desc, pins in res:
            it = QListWidgetItem(f"{lib_id}   ({pins} p.)   {desc[:90]}")
            it.setData(Qt.UserRole, lib_id)
            if pins == n:
                it.setForeground(QColor("#8BC34A"))
            self.list.addItem(it)
        self.info.setText(f"{len(res)} resultados{' (se muestran los primeros 400)' if len(res) >= 400 else ''} · "
                          f"en verde: misma cantidad de pines que en la placa · {K.LIBS.describe()}")
        if self.list.count():
            self.list.setCurrentRow(0)

    def on_item(self, it, _=None):
        self.preview.set_symbol(K.LIBS.symbol(it.data(Qt.UserRole)) if it else None)

    def use_generic(self):
        self.chosen = ""
        self.accept()

    def ok(self):
        it = self.list.currentItem()
        if it:
            self.chosen = it.data(Qt.UserRole)
            self.accept()


class PinMapDialog(QDialog):
    """Qué pin de la placa corresponde a cada pin del símbolo."""

    def __init__(self, parent, comp, sym):
        super().__init__(parent)
        self.comp, self.sym = comp, sym
        self.setWindowTitle(f"Pines de {comp['ref']} ↔ {sym.lib_id}")
        self.resize(640, 560)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(f"Para cada pin del símbolo elegí el pin de la placa. "
                             f"<br><b>{comp['ref']}</b>: {len(comp['pins'])} pines en la placa · "
                             f"símbolo con {sym.pin_count()} pines"))
        self.spins = sym.all_pins()
        self.bpins = sorted(comp["pins"], key=lambda q: M.natural_key(q["num"]))
        top = QHBoxLayout()
        self.order = None
        if 2 <= len(self.spins) <= 4 and len(self.bpins) == len(self.spins):
            top.addWidget(QLabel("Orden de las patas de la placa:"))
            self.order = QComboBox()
            self.order.addItem("— elegir —", None)
            for perm in itertools.permutations(self.spins):
                txt = "-".join(sp.name if sp.name not in ("", "~") else sp.num for sp in perm)
                self.order.addItem(f"{'-'.join(q['num'] for q in self.bpins)}  =  {txt}", [sp.num for sp in perm])
            self.order.currentIndexChanged.connect(self.on_order)
            top.addWidget(self.order, 1)
        by_num = QPushButton("Por número")
        by_num.setToolTip("Cada pin del símbolo con el pin de la placa que tiene el mismo número")
        by_num.clicked.connect(self.by_number)
        top.addWidget(by_num)
        lay.addLayout(top)
        self.table = QTableWidget(len(self.spins), 4)
        self.table.setHorizontalHeaderLabels(["Unidad", "Pin símbolo", "Nombre", "Pin de la placa"])
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        cur = S.pin_map(comp, sym)
        self.combos = []
        for r, sp in enumerate(self.spins):
            self.table.setItem(r, 0, QTableWidgetItem(sym.unit_letter(sp.unit) if sp.unit else "todas"))
            self.table.setItem(r, 1, QTableWidgetItem(sp.num))
            self.table.setItem(r, 2, QTableWidgetItem("" if sp.name == "~" else sp.name))
            cb = QComboBox()
            cb.addItem("— sin pin de la placa —", "")
            for q in self.bpins:
                cb.addItem(f"{q['num']}" + (f" · {q['name']}" if q["name"] else "") +
                           (f"   [{q['net']}]" if q["net"] else ""), q["id"])
            bp = cur.get(sp.num)
            cb.setCurrentIndex(cb.findData(bp["id"]) if bp else 0)
            cb.currentIndexChanged.connect(self.update_info)
            self.table.setCellWidget(r, 3, cb)
            self.combos.append(cb)
        lay.addWidget(self.table, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.update_info()

    def on_order(self):
        nums = self.order.currentData()
        if not nums:
            return
        for snum, q in zip(nums, self.bpins):
            r = next(i for i, sp in enumerate(self.spins) if sp.num == snum)
            self.combos[r].setCurrentIndex(self.combos[r].findData(q["id"]))

    def by_number(self):
        by = {q["num"]: q["id"] for q in self.bpins}
        for sp, cb in zip(self.spins, self.combos):
            cb.setCurrentIndex(max(0, cb.findData(by.get(sp.num, ""))))

    def update_info(self):
        used = [cb.currentData() for cb in self.combos if cb.currentData()]
        dup = {u for u in used if used.count(u) > 1}
        unused = [q for q in self.bpins if q["id"] not in used]
        msg = []
        if dup:
            msg.append("⚠ Hay pines de la placa usados dos veces.")
        lost = [q for q in unused if q["net"]]
        if lost:
            msg.append("⚠ Pines de la placa con nodo que no quedan en el símbolo: " +
                       ", ".join(f"{q['num']} [{q['net']}]" for q in lost))
        elif unused:
            msg.append("Pines de la placa sin usar (sin nodo): " + ", ".join(q["num"] for q in unused))
        self.info.setText(" ".join(msg) or "✓ Todos los pines asignados.")

    def pinmap(self):
        return {sp.num: cb.currentData() or "" for sp, cb in zip(self.spins, self.combos)}
