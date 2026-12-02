import os
from utils.logger import get_logger

logger = get_logger(__name__)


def export_html_to_pdf(parent, html, default_filename):
    """
    HTML içeriğini standart A4 formatında PDF olarak kaydeder
    ve kullanıcıya dosyayı anında açma seçeneği sunar.
    """
    from PyQt6 import QtCore, QtGui
    from PyQt6.QtPrintSupport import QPrinter
    from PyQt6.QtGui import QTextDocument, QDesktopServices
    from PyQt6.QtWidgets import QFileDialog, QMessageBox

    file_path, _ = QFileDialog.getSaveFileName(
        parent, "PDF Olarak Kaydet", default_filename, "PDF Dosyaları (*.pdf);;Tüm Dosyalar (*)"
    )
    if not file_path:
        return None
    if not file_path.lower().endswith(".pdf"):
        file_path += ".pdf"

    try:
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(file_path)
        printer.setPageSize(QtGui.QPageSize(QtGui.QPageSize.PageSizeId.A4))
        printer.setPageMargins(QtCore.QMarginsF(10, 10, 10, 10), QtGui.QPageLayout.Unit.Millimeter)

        doc = QTextDocument()
        doc.setHtml(html)
        doc.print(printer)

        reply = QMessageBox.information(
            parent,
            "PDF Başarıyla Kaydedildi",
            f"PDF dökümü başarıyla oluşturuldu:\n\n{file_path}\n\nDosyayı şimdi açmak istiyor musunuz?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            try:
                if hasattr(os, "startfile"):
                    os.startfile(file_path)
                else:
                    QDesktopServices.openUrl(QtCore.QUrl.fromLocalFile(file_path))
            except OSError as exc:
                logger.warning("PDF dosyası otomatik açılamadı: %s", exc)
        return file_path
    except Exception as exc:
        logger.exception("PDF oluşturulurken hata: %s", exc)
        QMessageBox.critical(parent, "PDF Hatası", f"PDF oluşturulurken bir sorun oluştu:\n{exc}")
        return None
