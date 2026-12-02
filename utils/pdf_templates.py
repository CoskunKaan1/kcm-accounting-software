import html as html_lib
from datetime import datetime
from constants import PAYMENT_TYPE_LABELS
from utils.formatting import format_currency

_BASE_PDF_STYLE = """
    body {
        font-family: 'Segoe UI', Arial, Helvetica, sans-serif;
        margin: 24px 32px;
        color: #141B29;
        background-color: #ffffff;
    }
    .header-bar {
        border-bottom: 2px solid #0F4C81;
        padding-bottom: 8px;
        margin-bottom: 16px;
    }
    h1 {
        font-size: 16pt;
        font-weight: 800;
        color: #0F4C81;
        margin: 0 0 4px 0;
        letter-spacing: 0.2px;
    }
    .meta {
        font-size: 8.5pt;
        color: #5B667A;
    }
    .main-tbl {
        width: 100%;
        border-collapse: collapse;
        margin-top: 10px;
        font-size: 9pt;
    }
    .main-tbl th {
        background-color: #F0F4F8;
        color: #141B29;
        font-weight: 700;
        font-size: 8.5pt;
        padding: 7px 8px;
        border: 1px solid #CBD5E1;
        text-align: left;
    }
    .main-tbl td {
        padding: 6px 8px;
        border: 1px solid #E2E8F0;
        color: #1E293B;
    }
    .num {
        font-family: 'Cascadia Mono', 'Consolas', monospace;
        text-align: right;
        font-weight: 600;
    }
    .center {
        text-align: center;
    }
    .summary-tbl {
        width: 310px;
        float: right;
        border-collapse: collapse;
        margin-top: 14px;
        font-size: 9.5pt;
    }
    .summary-tbl td {
        border: 1px solid #CBD5E1;
        padding: 6px 10px;
    }
    .summary-tbl td.lbl {
        background-color: #F8FAFC;
        font-weight: 700;
        color: #141B29;
    }
    .summary-tbl td.val {
        font-family: 'Cascadia Mono', 'Consolas', monospace;
        text-align: right;
        font-weight: 700;
    }
    .footer-note {
        clear: both;
        margin-top: 26px;
        font-size: 8pt;
        color: #64748B;
        border-top: 1px solid #E2E8F0;
        padding-top: 6px;
    }
"""


def _agency_meta(agency_profile: dict = None) -> tuple[str, str, str]:
    prof = agency_profile or {}
    name = html_lib.escape(str(prof.get("agency_name") or "KCM Sigorta"))
    parts = [name]
    if prof.get("levha_no"):
        parts.append(f"Levha No: {html_lib.escape(str(prof['levha_no']))}")
    if prof.get("phone"):
        parts.append(f"Tel: {html_lib.escape(str(prof['phone']))}")
    parts.append(f"Düzenlenme: {datetime.now().strftime('%d.%m.%Y %H:%M')}")
    footer = html_lib.escape(str(prof.get("pdf_footer") or f"{prof.get('agency_name') or 'KCM Sigorta'} • Acente Yönetimi"))
    return name, " • ".join(parts), footer


def _format_net_balance_html(net_balance: float) -> str:
    if net_balance > 0.005:
        return f"<span style='color:#C83232;'>{format_currency(net_balance)} (Borç)</span>"
    if net_balance < -0.005:
        return f"<span style='color:#157F52;'>{format_currency(abs(net_balance))} (Avans)</span>"
    return "<span style='color:#0F4C81;'>₺ 0,00 (Kapalı)</span>"


def _fx_suffix(t: tuple, curr_idx: int, orig_idx: int, rate_idx: int) -> str:
    if len(t) > rate_idx and (t[curr_idx] or "TRY") != "TRY":
        curr = t[curr_idx]
        orig = float(t[orig_idx] or 0)
        rate = float(t[rate_idx] or 1.0)
        return f" [{format_currency(orig, curr)} @ {rate:.4f}]"
    return ""


def build_customer_statement_html(
    customer_name: str,
    transactions: list,
    total_paid: float,
    total_debt: float,
    is_selected_subset: bool = False,
    agency_profile: dict = None,
) -> str:
    c_name_esc = html_lib.escape(customer_name)
    _, meta_line, footer_txt = _agency_meta(agency_profile)
    net_balance = round(total_debt - total_paid, 2)
    title_txt = f"{c_name_esc} — Seçili Hareket Dökümü" if is_selected_subset else f"{c_name_esc} — Müşteri Hesap Ekstresi"

    rows_html = ""
    for t in transactions:
        is_inc = len(t) > 3 and t[3] == "income"
        t_date = html_lib.escape(str(t[5])[:16]) if (len(t) > 5 and t[5]) else "—"
        t_type = "Tahsilat" if is_inc else "Poliçe / Borç"
        t_amt = format_currency(float(t[1]) if len(t) > 1 else 0.0)
        pol_info = f"{t[7] or ''} {t[6] or ''}".strip() if len(t) > 7 else ""
        plate_str = str(t[9]).strip() if (len(t) > 9 and t[9]) else ""
        raw_desc = (t[2] or pol_info or "—")
        if is_inc and plate_str and plate_str not in raw_desc:
            raw_desc += f" ({plate_str})"
        raw_desc += _fx_suffix(t, 12, 13, 14)
        t_desc = html_lib.escape(str(raw_desc))
        t_pay_val = PAYMENT_TYPE_LABELS.get(t[4], t[4] or "Nakit") if len(t) > 4 else "Nakit"
        t_pay = html_lib.escape(str(t_pay_val))

        rows_html += f"""
        <tr>
            <td>{t_date}</td>
            <td>{t_type}</td>
            <td>{t_desc}</td>
            <td>{t_pay}</td>
            <td class="num">{t_amt}</td>
        </tr>"""

    empty_row = '<tr><td colspan="5" class="center" style="padding:16px;">Kayıt bulunamadı.</td></tr>'
    return f"""
    <html>
    <head><meta charset="utf-8"><style>{_BASE_PDF_STYLE}</style></head>
    <body>
        <div class="header-bar">
            <h1>{title_txt}</h1>
            <div class="meta">{meta_line}</div>
        </div>
        <table class="main-tbl">
            <thead>
                <tr>
                    <th style="width: 19%;">Tarih</th>
                    <th style="width: 14%;">İşlem Türü</th>
                    <th style="width: 37%;">Açıklama / Poliçe</th>
                    <th style="width: 14%;">Ödeme Şekli</th>
                    <th style="width: 16%; text-align:right;">Tutar (Baz TL)</th>
                </tr>
            </thead>
            <tbody>{rows_html if rows_html else empty_row}</tbody>
        </table>
        <table class="summary-tbl">
            <tr><td class="lbl">Toplam Tahsilat:</td><td class="val">{format_currency(total_paid)}</td></tr>
            <tr><td class="lbl">Toplam Borç:</td><td class="val">{format_currency(total_debt)}</td></tr>
            <tr><td class="lbl">Net Bakiye:</td><td class="val">{_format_net_balance_html(net_balance)}</td></tr>
        </table>
        <div class="footer-note">{footer_txt}</div>
    </body>
    </html>
    """


def build_global_transactions_html(
    transactions: list,
    total_paid: float,
    total_debt: float,
    is_selected_subset: bool = False,
    agency_profile: dict = None,
) -> str:
    _, meta_line, footer_txt = _agency_meta(agency_profile)
    net_balance = round(total_debt - total_paid, 2)
    title_txt = "Seçili İşlemler — Hareket Dökümü" if is_selected_subset else "Genel Poliçe & Tahsilat Dökümü"

    rows_html = ""
    for t in transactions:
        is_inc = len(t) > 3 and t[3] == "income"
        t_date = html_lib.escape(str(t[5])[:16]) if (len(t) > 5 and t[5]) else "—"
        t_cust = html_lib.escape(str(t[6])) if len(t) > 6 else "—"
        t_type = "Tahsilat" if is_inc else "Poliçe / Borç"
        t_amt = format_currency(float(t[1]) if len(t) > 1 else 0.0)
        pol_info = f"{t[8] or ''} {t[7] or ''}".strip() if len(t) > 8 else ""
        plate_str = str(t[10]).strip() if (len(t) > 10 and t[10]) else ""
        raw_desc = (t[2] or pol_info or "—")
        if is_inc and plate_str and plate_str not in raw_desc:
            raw_desc += f" ({plate_str})"
        raw_desc += _fx_suffix(t, 15, 16, 17)
        t_desc = html_lib.escape(str(raw_desc))
        t_pay_val = PAYMENT_TYPE_LABELS.get(t[4], t[4] or "Nakit") if len(t) > 4 else "Nakit"
        t_pay = html_lib.escape(str(t_pay_val))

        rows_html += f"""
        <tr>
            <td>{t_date}</td>
            <td><strong>{t_cust}</strong></td>
            <td>{t_type}</td>
            <td>{t_desc}</td>
            <td>{t_pay}</td>
            <td class="num">{t_amt}</td>
        </tr>"""

    empty_row = '<tr><td colspan="6" class="center" style="padding:16px;">Kayıt bulunamadı.</td></tr>'
    return f"""
    <html>
    <head><meta charset="utf-8"><style>{_BASE_PDF_STYLE}</style></head>
    <body>
        <div class="header-bar">
            <h1>{title_txt}</h1>
            <div class="meta">{meta_line}</div>
        </div>
        <table class="main-tbl">
            <thead>
                <tr>
                    <th style="width: 17%;">Tarih</th>
                    <th style="width: 21%;">Müşteri</th>
                    <th style="width: 12%;">Tür</th>
                    <th style="width: 24%;">Açıklama</th>
                    <th style="width: 12%;">Ödeme</th>
                    <th style="width: 14%; text-align:right;">Tutar (TL)</th>
                </tr>
            </thead>
            <tbody>{rows_html if rows_html else empty_row}</tbody>
        </table>
        <table class="summary-tbl">
            <tr><td class="lbl">Toplam Tahsilat:</td><td class="val">{format_currency(total_paid)}</td></tr>
            <tr><td class="lbl">Toplam Borç:</td><td class="val">{format_currency(total_debt)}</td></tr>
            <tr><td class="lbl">Net Bakiye:</td><td class="val">{_format_net_balance_html(net_balance)}</td></tr>
        </table>
        <div class="footer-note">{footer_txt}</div>
    </body>
    </html>
    """


def build_renewals_pdf_html(title: str, records: list, agency_profile: dict = None) -> str:
    _, meta_line, footer_txt = _agency_meta(agency_profile)
    rows_html = ""
    total_premium = 0.0
    for rec in records:
        amt_num = float(rec[8]) if rec[8] else 0.0
        total_premium += amt_num
        c_name = html_lib.escape(str(rec[2]))
        phone = html_lib.escape(str(rec[3])) if rec[3] else "—"
        plate = html_lib.escape(str(rec[4])) if rec[4] else "—"
        pol_type = html_lib.escape(str(rec[5])) if rec[5] else "—"
        comp_name = html_lib.escape(str(rec[6])) if rec[6] else "—"
        pol_no = html_lib.escape(str(rec[7])) if rec[7] else "—"
        end_date = html_lib.escape(str(rec[9])) if rec[9] else "—"

        rows_html += f"""
        <tr>
            <td><strong>{c_name}</strong></td>
            <td>{phone}</td>
            <td class="center"><strong>{plate}</strong></td>
            <td>{pol_type}</td>
            <td>{comp_name}</td>
            <td>{pol_no}</td>
            <td class="num">{format_currency(amt_num)}</td>
            <td class="center" style="color:#C83232; font-weight:700;">{end_date}</td>
        </tr>"""

    empty_row = '<tr><td colspan="8" class="center" style="padding:16px;">Kayıt bulunamadı.</td></tr>'
    return f"""
    <html>
    <head><meta charset="utf-8"><style>{_BASE_PDF_STYLE}</style></head>
    <body>
        <div class="header-bar">
            <h1>{html_lib.escape(title)}</h1>
            <div class="meta">{meta_line} • Toplam Poliçe: {len(records)} Adet</div>
        </div>
        <table class="main-tbl">
            <thead>
                <tr>
                    <th>Müşteri</th>
                    <th>Telefon</th>
                    <th class="center">Plaka</th>
                    <th>Poliçe Türü</th>
                    <th>Sigorta Şirketi</th>
                    <th>Poliçe No</th>
                    <th style="text-align:right;">Tutar (TL)</th>
                    <th class="center">Vade Bitiş</th>
                </tr>
            </thead>
            <tbody>{rows_html if rows_html else empty_row}</tbody>
        </table>
        <div style="margin-top: 14px; text-align: right; font-size: 10pt; font-weight: 800; color: #0F4C81;">
            Toplam Yenilenecek Prim Tutarı: {format_currency(total_premium)}
        </div>
        <div class="footer-note">{footer_txt}</div>
    </body>
    </html>
    """


def build_production_report_html(year: int, month_text: str, data: dict, agency_profile: dict = None) -> str:
    agency_name, meta_line, footer_txt = _agency_meta(agency_profile)
    total_policies = sum(r[1] for r in data['companies'])
    total_premium = sum(r[2] for r in data['companies'])
    total_commission = sum((r[3] if len(r) > 3 else 0.0) for r in data['companies'])

    comp_rows = ""
    for r in data['companies']:
        comm_val = r[3] if len(r) > 3 else 0.0
        comp_rows += f"""
        <tr>
            <td><strong>{html_lib.escape(str(r[0]))}</strong></td>
            <td class="center">{r[1]} Adet</td>
            <td class="num">{format_currency(r[2])}</td>
            <td class="num" style="color:#B86E00;">{format_currency(comm_val)}</td>
        </tr>"""

    type_rows = ""
    for r in data['types']:
        comm_val = r[3] if len(r) > 3 else 0.0
        type_rows += f"""
        <tr>
            <td><strong>{html_lib.escape(str(r[0]))}</strong></td>
            <td class="center">{r[1]} Adet</td>
            <td class="num">{format_currency(r[2])}</td>
            <td class="num" style="color:#B86E00;">{format_currency(comm_val)}</td>
        </tr>"""

    return f"""
    <html>
    <head><meta charset="utf-8"><style>{_BASE_PDF_STYLE}</style></head>
    <body>
        <div class="header-bar">
            <h1>{agency_name.upper()} — ACENTE ÜRETİM &amp; KOMİSYON RAPORU</h1>
            <div class="meta">Dönem: {year} - {html_lib.escape(month_text)} • {meta_line}</div>
        </div>
        <table style="width:100%; border-collapse:collapse; margin-bottom:14px; background:#F0F4F8; border:1px solid #0F4C81;">
            <tr>
                <td style="padding:10px 14px; font-size:10pt; font-weight:800; color:#0F4C81; border:none;">
                    Kesilen Poliçe: {total_policies} Adet
                </td>
                <td style="padding:10px 14px; font-size:10pt; font-weight:800; color:#157F52; text-align:center; border:none;">
                    Toplam Prim Cirosu: {format_currency(total_premium)}
                </td>
                <td style="padding:10px 14px; font-size:10pt; font-weight:800; color:#B86E00; text-align:right; border:none;">
                    Tahmini Net Komisyon: {format_currency(total_commission)}
                </td>
            </tr>
        </table>
        <table style="width:100%; border:none;">
            <tr>
                <td style="width:50%; vertical-align:top; border:none; padding-right:8px;">
                    <h3 style="color:#141B29; font-size:10.5pt; margin:4px 0;">Şirket Bazında Dağılım</h3>
                    <table class="main-tbl">
                        <thead><tr><th>Sigorta Şirketi</th><th class="center">Adet</th><th style="text-align:right;">Prim</th><th style="text-align:right;">Komisyon</th></tr></thead>
                        <tbody>{comp_rows if comp_rows else '<tr><td colspan="4" class="center">Kayıt yok.</td></tr>'}</tbody>
                    </table>
                </td>
                <td style="width:50%; vertical-align:top; border:none; padding-left:8px;">
                    <h3 style="color:#141B29; font-size:10.5pt; margin:4px 0;">Branş / Ürün Dağılımı</h3>
                    <table class="main-tbl">
                        <thead><tr><th>Poliçe Türü</th><th class="center">Adet</th><th style="text-align:right;">Prim</th><th style="text-align:right;">Komisyon</th></tr></thead>
                        <tbody>{type_rows if type_rows else '<tr><td colspan="4" class="center">Kayıt yok.</td></tr>'}</tbody>
                    </table>
                </td>
            </tr>
        </table>
        <div class="footer-note">{footer_txt}</div>
    </body>
    </html>
    """
