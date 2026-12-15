"""Módulo 3 — Netlist: resumen, revisión y exportación. (El módulo 4 — Esquemático — está en sch_tab.py.)"""
import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPixmap
from PySide6.QtWidgets import (QComboBox, QFileDialog, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QListWidget,
                               QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton, QSplitter,
                               QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import model as M


class NetlistTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        lay = QHBoxLayout(self)
        split = QSplitter(Qt.Horizontal)
        lay.addWidget(split)

        left = QWidget()
        ll = QVBoxLayout(left)
        self.summary = QLabel()
        self.summary.setStyleSheet("font-size:11pt")
        ll.addWidget(self.summary)
        g = QGroupBox("Nodos")
        gl = QVBoxLayout(g)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Nodo", "Conexiones", "Pines"])
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        gl.addWidget(self.table)
        ll.addWidget(g, 3)
        g = QGroupBox("Revisión")
        gl = QVBoxLayout(g)
        self.warnings = QListWidget()
        gl.addWidget(self.warnings)
        ll.addWidget(g, 2)
        split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        row = QHBoxLayout()
        row.addWidget(QLabel("Formato:"))
        self.fmt = QComboBox()
        for key, label, ext, fn in M.FORMATS:
            self.fmt.addItem(label, key)
        row.addWidget(self.fmt, 1)
        self.b_export = QPushButton("Exportar…")
        self.b_export.setStyleSheet("font-weight:bold; padding:4px 14px")
        row.addWidget(self.b_export)
        rl.addLayout(row)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setFont(QFont("Consolas", 9))
        self.preview.setLineWrapMode(QPlainTextEdit.NoWrap)
        rl.addWidget(self.preview, 1)
        note = QLabel("KiCad: el .net se importa en el editor de PCB (Archivo → Importar → Netlist). "
                      "El formato JSON guarda todo: componentes, pines y nodos.")
        note.setWordWrap(True)
        note.setStyleSheet("color:#999")
        rl.addWidget(note)
        split.addWidget(right)
        split.setSizes([520, 760])

        self.fmt.currentIndexChanged.connect(self.update_preview)
        self.b_export.clicked.connect(self.export)
        self.table.itemDoubleClicked.connect(self.goto_net)

    def refresh(self):
        p = self.app.project
        by = M.used_nets(p)
        comps = p["components"]
        total = sum(len(c["pins"]) for c in comps)
        done = sum(1 for c in comps for q in c["pins"] if q["net"])
        self.summary.setText(f"<b>{len(comps)}</b> componentes · <b>{len(by)}</b> nodos con conexiones · "
                             f"<b>{done}</b> de <b>{total}</b> pines asignados")
        self.table.setRowCount(len(by))
        for r, (net, pins) in enumerate(sorted(by.items(), key=lambda kv: M.natural_key(kv[0]))):
            pm = QPixmap(12, 12)
            pm.fill(QColor(M.net_color(p, net)))
            it = QTableWidgetItem(QIcon(pm), net)
            it.setData(Qt.UserRole, net)
            self.table.setItem(r, 0, it)
            n = QTableWidgetItem(str(len(pins)))
            n.setTextAlignment(Qt.AlignCenter)
            if len(pins) < 2:
                n.setForeground(QColor("#FFB74D"))
            self.table.setItem(r, 1, n)
            self.table.setItem(r, 2, QTableWidgetItem(", ".join(f"{c['ref']}-{q['num']}" for c, q in pins)))
        self.table.resizeColumnToContents(0)
        self.warnings.clear()
        warns = M.check(p)
        if not warns and comps:
            self.warnings.addItem(QListWidgetItem("✓ Sin observaciones"))
        for w in warns:
            it = QListWidgetItem("⚠ " + w)
            it.setForeground(QColor("#FFB74D"))
            self.warnings.addItem(it)
        self.update_preview()

    def current_format(self):
        key = self.fmt.currentData()
        return next(f for f in M.FORMATS if f[0] == key)

    def update_preview(self):
        self.preview.setPlainText(self.current_format()[3](self.app.project))

    def export(self):
        key, label, ext, fn = self.current_format()
        if not self.app.project["components"]:
            QMessageBox.information(self, "Exportar", "Todavía no hay componentes.")
            return
        base = os.path.splitext(self.app.path)[0] if self.app.path else "netlist"
        suffix = "_bom" if key == "bom" else ""
        path, _ = QFileDialog.getSaveFileName(self, "Exportar " + label, f"{base}{suffix}.{ext}",
                                              f"{label} (*.{ext});;Todos los archivos (*)")
        if not path:
            return
        enc = "utf-8-sig" if ext == "csv" else "utf-8"
        with open(path, "w", encoding=enc, newline="") as f:
            f.write(fn(self.app.project))
        self.app.status(f"Exportado: {path}")

    def goto_net(self, item):
        net = self.table.item(item.row(), 0).data(Qt.UserRole)
        self.app.show_net(net)


class SchematicTab(QWidget):
    def __init__(self, app):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.addStretch(1)
        t = QLabel("<h2>Módulo 4 — Esquemático automático</h2>"
                   "<p>Próximamente: a partir de los componentes y nodos relevados se dibujará el esquemático "
                   "automáticamente (símbolos por tipo de componente, nodos de alimentación y tierra, "
                   "ubicación y ruteo de cables).</p>"
                   "<p>Mientras tanto podés exportar la netlist (módulo 3) en formato KiCad o JSON; el proyecto "
                   "ya guarda todo lo necesario: referencia, tipo, valor, encapsulado, número y nombre de cada "
                   "pin y su nodo.</p>")
        t.setWordWrap(True)
        t.setAlignment(Qt.AlignCenter)
        t.setMaximumWidth(720)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(t)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(2)
