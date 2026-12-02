import ast
import glob
import os
import re
import sqlite3
import tempfile
import unittest
from datetime import datetime

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from constants import BASE_DIR, normalize_payment_type
from database.db import Database
from utils.currency_service import parse_tcmb_xml
from utils.formatting import (
    format_currency,
    hash_pin,
    verify_pin,
    tr_lower,
    title_case_tr,
    validate_tc_or_vkn,
    last_n_calendar_months,
)
from utils.csv_io import write_customers_csv, import_customers_from_csv
from utils.policy_pdf_parser import parse_policy_text, parse_turkish_currency, format_plate
from utils.qr_scanner import parse_ruhsat_qr, read_qr_from_image
from utils.whatsapp import clean_phone_for_whatsapp
from utils.pdf_templates import (
    build_customer_statement_html,
    build_global_transactions_html,
    build_renewals_pdf_html,
    build_production_report_html,
)
from ui.theme import DARK_TOKENS, LIGHT_TOKENS
from ui.styles import DARK_QSS, LIGHT_QSS

try:
    from PyQt6 import QtWidgets
    HAS_PYQT6 = True
    _APP = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
except ImportError:
    HAS_PYQT6 = False
    _APP = None


class DatabaseAndAccountingTests(unittest.TestCase):
    def setUp(self):
        self.db = Database(":memory:")

    def tearDown(self):
        self.db.close()

    def test_negative_advance_preserved_on_customer_update(self):
        cid = self.db.add_customer("İbrahim", "Işık", "", "05321112233", "İstanbul", "", -500.0, "34 abc 12", "aa 123456")
        cust = self.db.get_customer(cid)
        self.assertEqual(cust[7], -500.0)

        self.db.update_customer(cid, "İbrahim", "Işık", "", "05329998877", "İstanbul", "", -500.0, "34 ABC 12", "AA 123456")
        updated = self.db.get_customer(cid)
        self.assertEqual(updated[7], -500.0)
        txs = self.db.get_transactions(cid)
        self.assertEqual(len(txs), 1)

    def test_production_report_excludes_opening_and_calculates_commission(self):
        now_year = datetime.now().year
        now_month = datetime.now().month
        cid = self.db.add_customer("Ayşe", "Yılmaz", "", "05331234567", "", "", 1500.0)
        self.db.update_customer(cid, "Ayşe", "Yılmaz", "", "05331234567", "", "", 2000.0)

        rep_before = self.db.get_company_production_report(now_year, now_month)
        self.assertEqual(sum(r[1] for r in rep_before["companies"]), 0)
        self.assertEqual(sum(r[2] for r in rep_before["companies"]), 0.0)

        # Kasko varsayılan komisyon oranı %15 -> 10.000 TL için 1.500 TL komisyon
        self.db.add_transaction(
            cid, 10000.00, "Kasko Poliçesi", "expense", "card",
            policy_type="Kasko", insurance_company="Allianz Sigorta",
            policy_no="998877", plate_no="34 KCM 01", end_date="2027-05-01"
        )
        rep_after = self.db.get_company_production_report(now_year, now_month)
        self.assertEqual(rep_after["companies"][0][0], "Allianz Sigorta")
        self.assertEqual(rep_after["companies"][0][1], 1)
        self.assertAlmostEqual(rep_after["companies"][0][2], 10000.0)
        self.assertAlmostEqual(rep_after["companies"][0][3], 1500.0)

    def test_tcmb_xml_parsing_and_historical_rate_immutability(self):
        sample_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <Tarih_Date Tarih="24.11.2026" Date="11/24/2026">
            <Currency Kod="USD" CurrencyCode="USD">
                <Unit>1</Unit>
                <Isim>ABD DOLARI</Isim>
                <ForexBuying>36.1000</ForexBuying>
                <ForexSelling>36.2000</ForexSelling>
                <BanknoteSelling>36.3500</BanknoteSelling>
            </Currency>
            <Currency Kod="EUR" CurrencyCode="EUR">
                <Unit>1</Unit>
                <Isim>EURO</Isim>
                <ForexBuying>38.4000</ForexBuying>
                <ForexSelling>38.5000</ForexSelling>
                <BanknoteSelling>38.6500</BanknoteSelling>
            </Currency>
            <Currency Kod="GBP" CurrencyCode="GBP">
                <Unit>10</Unit>
                <Isim>İNGİLİZ STERLİNİ</Isim>
                <ForexBuying>450.0000</ForexBuying>
                <ForexSelling>455.0000</ForexSelling>
                <BanknoteSelling>458.0000</BanknoteSelling>
            </Currency>
        </Tarih_Date>"""
        b_date, rates = parse_tcmb_xml(sample_xml)
        self.assertEqual(b_date, "24.11.2026")
        self.assertEqual(len(rates), 3)
        gbp_entry = [r for r in rates if r["currency"] == "GBP"][0]
        self.assertAlmostEqual(gbp_entry["forex_selling"], 45.5)

        self.db.save_exchange_rates(rates, b_date)
        self.assertAlmostEqual(self.db.get_effective_rate("EUR"), 38.5)
        self.assertAlmostEqual(self.db.get_effective_rate("TRY"), 1.0)

        # 200 EUR poliçe kes -> baz TL borcu 200 * 38.5 = 7700.00 ₺
        cid = self.db.add_customer("Murat", "Demir", "", "05328889900", "", "", 0.0)
        self.db.add_transaction(
            cid, 7700.0, "Yurtdışı Sağlık", "expense", "card",
            policy_type="Seyahat Sağlık", insurance_company="AXA Sigorta",
            currency="EUR", original_amount=200.0, exchange_rate=38.5
        )
        self.assertAlmostEqual(self.db.get_customer(cid)[7], 7700.0)

        # Ertesi gün TCMB EUR kuru 42.00'a çıksa bile geçmiş müşteri borcu 7700.00 ₺ olarak sabit kalmalı
        self.db.set_manual_exchange_rate("EUR", 42.0)
        self.assertAlmostEqual(self.db.get_effective_rate("EUR"), 42.0)
        self.assertAlmostEqual(self.db.get_customer(cid)[7], 7700.0)
        tx = self.db.get_transactions(cid)[0]
        self.assertEqual(tx[12], "EUR")
        self.assertAlmostEqual(tx[13], 200.0)
        self.assertAlmostEqual(tx[14], 38.5)

    def test_installment_plan_generation_and_collection(self):
        cid = self.db.add_customer("Deniz", "Aydın", "", "05351112233", "", "", 0.0)
        today_str = datetime.now().strftime("%Y-%m-%d")
        tx_id = self.db.add_transaction(
            cid, 9000.0, "Kasko Taksitli", "expense", "card",
            date=today_str, policy_type="Kasko", insurance_company="HDI Sigorta",
            end_date="2027-11-24", installment_count=3
        )
        insts = self.db.get_installments(transaction_id=tx_id)
        self.assertEqual(len(insts), 3)
        self.assertAlmostEqual(sum(r[4] for r in insts), 9000.0)
        self.assertAlmostEqual(self.db.get_customer(cid)[7], 9000.0)

        # İlk taksit bildirimlerde görünmeli
        notifs = self.db.get_all_notifications(max_days=30)
        self.assertTrue(any(n["source"] == "installment" and n["id"] == tx_id for n in notifs))

        # 1. taksiti tahsil et -> borç 6000 TL'ye düşmeli
        self.assertTrue(self.db.mark_installment_paid(insts[0][0], create_income_tx=True))
        self.assertAlmostEqual(self.db.get_customer(cid)[7], 6000.0)

    def test_backup_restore_settings_lists_and_pin(self):
        pin_h = hash_pin("2580")
        self.assertTrue(verify_pin("2580", pin_h))
        self.assertFalse(verify_pin("0000", pin_h))

        with tempfile.TemporaryDirectory() as tmp:
            db_file = os.path.join(tmp, "main.db")
            bk_file = os.path.join(tmp, "backup.db")
            live_db = Database(db_file)
            try:
                live_db.add_customer("Ali", "Veli", "", "05320000001", "", "", 100.0)
                live_db.save_agency_profile({"agency_name": "Yıldız Sigorta", "phone": "0212 000 00 00"})
                live_db.save_active_companies(["Allianz Sigorta", "Özel Test Sigorta"])

                # Yedek al
                bk_conn = sqlite3.connect(bk_file)
                live_db.conn.backup(bk_conn)
                bk_conn.close()

                # Sonradan ekstra müşteri ekle, sonra yedeğe geri dön
                live_db.add_customer("Sonradan", "Eklenen", "", "05320000002", "", "", 500.0)
                self.assertEqual(len(live_db.list_customers()), 2)

                live_db.restore_from_backup(bk_file)
                self.assertEqual(len(live_db.list_customers()), 1)
                self.assertEqual(live_db.get_agency_profile()["agency_name"], "Yıldız Sigorta")
                self.assertIn("Özel Test Sigorta", live_db.get_active_companies())
            finally:
                live_db.close()

    def test_legacy_migration_marks_adjustments_and_normalizes_payments(self):
        with tempfile.TemporaryDirectory() as tmp:
            legacy_db = os.path.join(tmp, "legacy.db")
            conn = sqlite3.connect(legacy_db)
            conn.execute("CREATE TABLE customers (id INTEGER PRIMARY KEY, first_name TEXT, last_name TEXT, tc_no TEXT, phone TEXT, address TEXT, notes TEXT, debt REAL)")
            conn.execute("CREATE TABLE transactions (id INTEGER PRIMARY KEY, customer_id INTEGER, amount REAL, description TEXT, transaction_type TEXT, payment_type TEXT, date TEXT)")
            conn.execute("INSERT INTO customers (id, first_name, last_name, debt) VALUES (1, 'Eski', 'Müşteri', 500)")
            conn.execute("INSERT INTO transactions (customer_id, amount, description, transaction_type, payment_type, date) VALUES (1, 500, 'Açılış Borç Bakiyesi', 'expense', 'credit_card', '2026-01-01 10:00:00')")
            conn.commit()
            conn.close()

            migrated = Database(legacy_db)
            try:
                rep = migrated.get_company_production_report(2026, 1)
                self.assertEqual(sum(r[1] for r in rep["companies"]), 0)
                txs = migrated.get_transactions(1)
                self.assertEqual(txs[0][4], "card")
                self.assertEqual(txs[0][12], "TRY")
            finally:
                migrated.close()

    def test_balance_recalculation_and_filtered_stats(self):
        cid = self.db.add_customer("Kaan", "Coşkun", "", "05441112233", "", "", 0)
        tx1 = self.db.add_transaction(
            cid, -10000.10, "Kasko", "expense", "credit_card",
            date="2026-03-10 10:00:00", policy_type="Kasko", insurance_company="AXA Sigorta"
        )
        tx2 = self.db.add_transaction(
            cid, 4000.05, "Peşinat", "income", "cash",
            date="2026-03-11 12:00:00"
        )
        self.assertAlmostEqual(self.db.get_customer(cid)[7], 6000.05)

        card_stats = self.db.get_transaction_stats(cid, filters={"payment": "card"})
        self.assertAlmostEqual(card_stats["total_debt"], 10000.10)
        self.assertAlmostEqual(card_stats["total_paid"], 0.0)

        self.db.update_transaction(tx2, 6000.10, "Tam Ödeme", "income", "cash", date="2026-03-11 12:00:00")
        self.assertAlmostEqual(self.db.get_customer(cid)[7], 4000.00)
        self.db.delete_transaction(tx1)
        self.assertAlmostEqual(self.db.get_customer(cid)[7], -6000.10)

    def test_multi_vehicle_policy_linked_collections_and_history(self):
        cid = self.db.add_customer("Emre", "Yılmaz", "", "05334445566", "", "", 0.0, "34 AA 100")
        tx_kasko = self.db.add_transaction(
            cid, 20000.0, "Kasko Kesimi", "expense", "card",
            date="2026-04-01 10:00:00", policy_type="Kasko",
            insurance_company="Allianz Sigorta", policy_no="K-100", plate_no="34 AA 100",
            installment_count=2,
        )
        tx_trafik = self.db.add_transaction(
            cid, 8000.0, "Trafik Kesimi", "expense", "cash",
            date="2026-04-02 11:00:00", policy_type="Trafik Sigortası",
            insurance_company="AXA Sigorta", policy_no="T-200", plate_no="06 BB 200",
        )

        # Kasko için 2 parçalı tahsilat, Trafik için tam tahsilat + 1 genel cari tahsilat
        pay1 = self.db.add_transaction(
            cid, 7500.0, "1. Parça Ödeme", "income", "card",
            date="2026-04-05 14:30:00", parent_transaction_id=tx_kasko,
        )
        pay2 = self.db.add_transaction(
            cid, 5000.0, "Havale Kısmi Ödeme", "income", "transfer",
            date="2026-04-10 09:15:00", parent_transaction_id=tx_kasko,
        )
        self.db.add_transaction(
            cid, 8000.0, "Peşin Tahsilat", "income", "cash",
            date="2026-04-12 16:00:00", parent_transaction_id=tx_trafik,
        )
        self.db.add_transaction(
            cid, 1500.0, "Genel Avans", "income", "cash",
            date="2026-04-13 10:00:00",
        )

        statuses = {p["id"]: p for p in self.db.get_customer_policies_with_payment_status(cid)}
        self.assertAlmostEqual(statuses[tx_kasko]["paid_amount"], 12500.0)
        self.assertAlmostEqual(statuses[tx_kasko]["remaining_amount"], 7500.0)
        self.assertEqual(statuses[tx_kasko]["payment_count"], 2)
        self.assertAlmostEqual(statuses[tx_trafik]["paid_amount"], 8000.0)
        self.assertAlmostEqual(statuses[tx_trafik]["remaining_amount"], 0.0)

        kasko_history = self.db.get_policy_collections(tx_kasko)
        self.assertEqual(len(kasko_history), 2)
        self.assertEqual(kasko_history[0]["id"], pay2)
        self.assertEqual(kasko_history[0]["plate_no"], "34 AA 100")
        self.assertEqual(kasko_history[0]["payment_type"], "transfer")
        self.assertEqual(kasko_history[1]["id"], pay1)

        # Taksit tahsilatı silinirse taksit tekrar ödenmedi (is_paid=0) olur
        insts = self.db.get_installments(transaction_id=tx_kasko)
        self.assertTrue(self.db.mark_installment_paid(insts[0][0], create_income_tx=True, payment_type="card"))
        linked_cols = self.db.get_policy_collections(tx_kasko)
        inst_pay_tx_id = linked_cols[0]["id"]
        self.assertEqual(self.db.get_installments(transaction_id=tx_kasko)[0][5], 1)
        self.db.delete_transaction(inst_pay_tx_id)
        self.assertEqual(self.db.get_installments(transaction_id=tx_kasko)[0][5], 0)

    def test_turkish_full_name_search_and_renewal_marking(self):
        cid = self.db.add_customer("Çağrı", "Şahin", "", "05551112233", "", "", 0, "06 çğş 99")
        self.assertEqual(len(self.db.list_customers("çağrı şahin")), 1)
        self.assertEqual(len(self.db.list_customers("ÇAĞRI ŞAHİN")), 1)

        today_str = datetime.now().strftime("%Y-%m-%d")
        tx_id = self.db.add_transaction(
            cid, 5000, "Trafik", "expense", "cash",
            policy_type="Trafik Sigortası", insurance_company="Sompo Sigorta", end_date=today_str
        )
        self.assertEqual(len(self.db.get_upcoming_renewals(days=15)), 1)
        self.assertEqual(len(self.db.get_all_notifications(max_days=30)), 1)

        self.db.mark_policy_renewed(tx_id, True)
        self.assertEqual(len(self.db.get_upcoming_renewals(days=15)), 0)
        self.assertEqual(len(self.db.get_all_notifications(max_days=30)), 0)

    def test_customer_personal_pdf_archive_and_transaction_link(self):
        cid = self.db.add_customer("Ahmet", "Kaya", "", "05327778899", "", "", 0.0, "34 KCM 99")
        with tempfile.TemporaryDirectory() as tmp:
            sample_pdf = os.path.join(tmp, "police_örnek.pdf")
            with open(sample_pdf, "wb") as f:
                f.write(b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n")

            tx_id = self.db.add_transaction(
                cid, 8500.0, "Kasko", "expense", "card",
                policy_type="Kasko", insurance_company="AXA Sigorta",
                policy_no="AXA-9901", plate_no="34 KCM 99",
                source_pdf_path=sample_pdf,
            )

            # İşlem üzerinden arşivlenen PDF bağlantısını kontrol et
            linked = self.db.get_document_for_transaction(tx_id)
            self.assertIsNotNone(linked)
            self.assertTrue(linked["exists"])
            self.assertEqual(linked["customer_id"], cid)
            self.assertEqual(linked["transaction_id"], tx_id)
            self.assertIn("34KCM99_Kasko_AXA-9901", linked["file_name"])
            self.assertTrue(linked["rel_path"].startswith(f"musteri_{cid}/"))

            # Aynı adla ikinci PDF eklendiğinde üzerine yazılmamalı (_2 son eki)
            doc2_id = self.db.add_customer_document(
                cid, sample_pdf, doc_type="Müşteri Belgesi",
                plate_no="34 KCM 99", policy_type="Kasko", policy_no="AXA-9901",
                replace_existing_for_tx=False,
            )
            docs = self.db.list_customer_documents(cid)
            self.assertEqual(len(docs), 2)
            self.assertTrue(any("_2.pdf" in d["file_name"] for d in docs))

            self.assertTrue(self.db.update_customer_document_title(doc2_id, "Ek Kasko Zeyilnamesi"))
            self.assertEqual(self.db.get_customer_document(doc2_id)["title"], "Ek Kasko Zeyilnamesi")

            # Müşteri silinince kişisel PDF arşivi klasörü de temizlenmeli
            cust_folder = self.db.get_customer_archive_folder(cid, create=False)
            self.assertTrue(os.path.isdir(cust_folder))
            self.db.delete_customer(cid)
            self.assertFalse(os.path.isdir(cust_folder))

    def test_pdf_auto_customer_matching_by_plate_tc_and_masked_fields(self):
        cid_semih = self.db.add_customer(
            "İbrahim Semih", "Güler", "53123457268", "05321112233", "", "", 0.0, "34 ABC 10"
        )
        # İkinci araç plakası sadece poliçe geçmişinde kayıtlı
        self.db.add_transaction(
            cid_semih, 12000.0, "Trafik", "expense", "card",
            policy_type="Trafik Sigortası", insurance_company="Sompo Sigorta", plate_no="34 FVC 295",
        )
        cid_ismail = self.db.add_customer(
            "İsmail", "Güler", "19876543210", "05339998877", "", "", 0.0, "34 ISM 99"
        )

        # 1. Tam Ad Soyad + maskeli TC ('5*********8') -> İbrahim Semih Güler
        m1 = self.db.find_matching_customers_for_pdf({
            "customer_name": "İbrahim Semih Güler",
            "tc_no": "5*********8",
            "plate_no": "34 NME 072",
        })
        self.assertTrue(m1)
        self.assertEqual(m1[0]["id"], cid_semih)

        # 2. Maskeli Ad Soyad ('İb**** Gü****') + 2. araç plakası ('34 FVC 295') -> İbrahim Semih Güler
        m2 = self.db.find_matching_customers_for_pdf({
            "customer_name": "İb**** Gü****",
            "tc_no": "53*******68",
            "plate_no": "34 FVC 295",
        })
        self.assertTrue(m2)
        self.assertEqual(m2[0]["id"], cid_semih)
        self.assertIn("Plaka", m2[0]["reasons"])

        # 3. Farklı isimli aynı soyadlı kişi ('İsmail Güler') -> doğru kişiyi (İsmail Güler) seçmeli
        m3 = self.db.find_matching_customers_for_pdf({
            "customer_name": "İsmail Güler",
            "tc_no": "",
            "plate_no": "",
        })
        self.assertEqual(len(m3), 1)
        self.assertEqual(m3[0]["id"], cid_ismail)

    def test_csv_export_import_roundtrip(self):
        self.db.add_customer("Zeynep", "Öztürk", "10000000146", "05320001122", "Kadıköy", "VIP", -750.25, "34 ZYN 34", "AB 654321")
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = os.path.join(tmp, "customers.csv")
            write_customers_csv(csv_path, self.db.list_customers())

            db2 = Database(":memory:")
            try:
                added, skipped = import_customers_from_csv(csv_path, db2)
                self.assertEqual(added, 1)
                self.assertEqual(skipped, 0)
                imported = db2.list_customers()[0]
                self.assertEqual(imported[1], "Zeynep")
                self.assertEqual(imported[2], "Öztürk")
                self.assertEqual(imported[3], "10000000146")
                self.assertEqual(imported[4], "05320001122")
                self.assertAlmostEqual(imported[7], -750.25)
                self.assertEqual(imported[8], "34 ZYN 34")
                self.assertEqual(imported[9], "AB 654321")
            finally:
                db2.close()


class ParserTemplateAndStaticTests(unittest.TestCase):
    def test_policy_pdf_parser_axa_currency_and_word_boundaries(self):
        sample = """
        AXA SİGORTA A.Ş.
        KONUT PAKET SİGORTA POLİÇESİ
        SERBEST MESLEK SAHİBİ İNDİRİMİ UYGULANMIŞTIR
        SİGORTALI ADI SOYADI: İSMAİL IŞIK
        POLİÇE NO: 44556677 / 0
        BAŞLANGIÇ - BİTİŞ TARİHİ: 01/04/2026 - 01/04/2027
        ÖDENECEK TUTAR: 450,80 EUR
        """
        parsed = parse_policy_text(sample)
        self.assertEqual(parsed["insurance_company"], "AXA Sigorta")
        self.assertEqual(parsed["policy_type"], "Konut Sigortası")
        self.assertEqual(parsed["policy_no"], "44556677")
        self.assertAlmostEqual(parsed["premium"], 450.80)
        self.assertEqual(parsed["currency"], "EUR")
        self.assertEqual(parsed["end_date"], "2027-04-01")

    def test_parse_turkish_currency_and_plate_edge_cases(self):
        self.assertAlmostEqual(parse_turkish_currency("13255,60.-TL"), 13255.60)
        self.assertAlmostEqual(parse_turkish_currency("13255.6.-TL"), 13255.60)
        self.assertAlmostEqual(parse_turkish_currency("9,385.92 TL 1. TAKSİT 19/01/2026 9,385.92 TL"), 9385.92)
        self.assertAlmostEqual(parse_turkish_currency("15.574,83 TL"), 15574.83)
        self.assertAlmostEqual(parse_turkish_currency("5,708.77"), 5708.77)
        self.assertEqual(format_plate("034 FVC295"), "34 FVC 295")
        self.assertEqual(format_plate("34KBG548 Rengi BEYAZ"), "34 KBG 548")
        self.assertEqual(format_plate("*"), "")

    def test_policy_pdf_parser_all_real_world_company_formats(self):
        # 1. Koru Sigorta Trafik Satış İptal
        koru_sample = """
        ZORUNLU MALİ SORUMLULUK SİGORTA POLİÇESİKARAYOLLARI MOTORLU ARAÇLAR
        TRF Satış İptal
        Poliçe No   Yenileme No   Zeyil No   Branş   Tanzim Tarihi   Başlangıç Tarihi   Bitiş Tarihi   Süre
        335580551        -          001       310     12.11.2026       11.11.2026        06.08.2027     268
        Acente Numarası   032175   Adı Soyadı   M***T U***R C***R
        Telefon/Fax   2128538900 /   TC Kimlik Numarası   3*********4
        Teknik Personel   FATİH COŞKUN   Cep Telefonu   555****42
        Model Yılı   2**3   Önceki Poliçe No   100000382965159
        Plaka   * K***5   Cins Bilgisi   Motosiklet
        Net Prim   5,097.11
        MADDİ ZARAR   800,000.00   Brüt Prim   5,708.77
        Koru Sigorta A.Ş. Vergi Levhası Bilgileri
        Erenköy Vergi Dairesi : 5800643588
        """
        k = parse_policy_text(koru_sample)
        self.assertEqual(k["insurance_company"], "Koru Sigorta")
        self.assertEqual(k["policy_type"], "Trafik Sigortası")
        self.assertEqual(k["policy_no"], "335580551")
        self.assertEqual(k["customer_name"], "M***t U***r C***r")
        self.assertEqual(k["tc_no"], "3*********4")
        self.assertEqual(k["phone"], "555****42")
        self.assertEqual(k["issue_date"], "2026-11-11")
        self.assertEqual(k["end_date"], "2027-08-06")
        self.assertAlmostEqual(k["premium"], 5708.77)

        # 2. Türkiye Sigorta Trafik (2. sayfada Önceki Şirket: ZURICH & Seyahat klozu tuzaklı)
        tr_trafik = """
        KARAYOLLARI MOTORLU ARAÇLAR ZORUNLU MALİ SORUMLULUK (TRAFİK SİGORTASI) SİGORTA POLİÇESİ
        Müşteri No   Acente No   Poliçe No   Ek Belge No   Tanzim Tarihi   Sigorta Başlangıç-Bitiş Tarihi   Süre (Gün)
        20074102564   6000382   896331309/0   0   18.11.2025   21.11.2025 - 21.11.2026   365
        Sigorta Şirketi Unvanı   TÜRKİYE SİGORTA AŞ
        Sigortalı Ad Soyad / Unvan   ÖMER FURKAN UYANIK
        T.C. Kimlik No / Vergi No   4***8***9** /
        Plaka   34 BPY674   Araç Modeli   2011
        Önceki Poliçe   29197215   Sasi numarasi   VF1KR1S0H45760107
        Motor Numarası   D4FD7F689851
        Araç Markası   RENAULT (OYAK)
        Net Prim   13.989,96 TL
        5. 18.04.2026 1.557,48 TL   Toplam Brüt Prim   15.574,83 TL
        Önceki Şirket Adı   ZURICH SİGORTA ANONİM ŞİRKETİ
        Araç Tipi   CLIO GRAND TOUR EXTREME 1.2
        Motorlu Kara Taşıtıyla Seyahat Eden Sürücünün Ferdi Kaza Sigortası Klozu
        """
        t1 = parse_policy_text(tr_trafik)
        self.assertEqual(t1["insurance_company"], "Türkiye Sigorta")
        self.assertEqual(t1["policy_type"], "Trafik Sigortası")
        self.assertEqual(t1["policy_no"], "896331309")
        self.assertEqual(t1["customer_name"], "Ömer Furkan Uyanık")
        self.assertEqual(t1["tc_no"], "4***8***9**")
        self.assertEqual(t1["plate_no"], "34 BPY 674")
        self.assertEqual(t1["chassis_no"], "VF1KR1S0H45760107")
        self.assertEqual(t1["engine_no"], "D4FD7F689851")
        self.assertEqual(t1["ruhsat_no"], "")
        self.assertEqual(t1["issue_date"], "2025-11-21")
        self.assertEqual(t1["end_date"], "2026-11-21")
        self.assertAlmostEqual(t1["premium"], 15574.83)

        # 3. Türkiye Sigorta DASK (bitişik kolon + acente telefonu ayrımı)
        dask_sample = """
        ZORUNLU DEPREM SİGORTASI ANA POLİÇE
        DASK Poliçe No :91252156
        Adres Kodu :1236794911
        Başlangıç Tarihi :17/11/2026   Tanzim Tarihi :17/11/2026
        Bitiş Tarihi :17/11/2027   Düzenleme Tarihi - Saati :17/11/2026 16:05
        Yenileme No :0   Ek Belge No :0   Oto. Yeni. Süresi :0
        Sigorta Şirketi Unvanı :TÜRKİYE SİGORTA A.Ş
        Sigorta Şirketi Poliçe No :1001200072
        Acente No :006000382   Levha No :T09121-11PN   Telefon :(212)853-89-00
        Adı Soyadı/Unvanı :YEŞİM İPEK
        TCKN/VKN/YKN :57*******90   Sabit Telefonu :
        Sigorta Ettiren Sıfatı :MAL SAHİBİ   Cep Telefonu :(533)*******02
        Poliçe Primi : 3.465,22
        """
        d = parse_policy_text(dask_sample)
        self.assertEqual(d["insurance_company"], "Türkiye Sigorta")
        self.assertEqual(d["policy_type"], "DASK (Deprem)")
        self.assertEqual(d["policy_no"], "91252156")
        self.assertEqual(d["customer_name"], "Yeşim İpek")
        self.assertEqual(d["tc_no"], "57*******90")
        self.assertEqual(d["phone"], "(533)*******02")
        self.assertEqual(d["ruhsat_no"], "")
        self.assertEqual(d["issue_date"], "2026-11-17")
        self.assertEqual(d["end_date"], "2027-11-17")
        self.assertAlmostEqual(d["premium"], 3465.22)

        # 4. AXA Sigorta Trafik
        axa_trafik = """
        AXA SİGORTA TRAFİK SİGORTASI POLİÇESİ
        Poliçe No: : 651600603   Acente No: : 13636929
        Müşteri No: : 196087067   Sigorta Süresi: : 365 Gün
        Başlangıç Tarihi: : 04/03/2026 12:00   Eski Poliçe No: : 551490358
        Bitiş Tarihi: : 04/03/202712:00   Ek Belge No : 0
        Sigortalının Adı Soyadı   HÜLYA YILDIZ
        Kimlik No :   527******40
        Motor No   10Q4EU0319742   Şasi No   VR3EFYHT2RJ563791
        Plaka No (Trafik)   34KBG548   Rengi   BEYAZ (Buz)
        Ruhsat Belge/Asbıs No   GV443312   Yolcu Yer Adedi   3
        Marka   PEUGEOT   Marka Tipi   PARTNER VAN   Model Bilgisi   2024
        Net Prim   16.370,65
        Ödenecek Prim   18.335,12
        """
        a1 = parse_policy_text(axa_trafik)
        self.assertEqual(a1["insurance_company"], "AXA Sigorta")
        self.assertEqual(a1["policy_type"], "Trafik Sigortası")
        self.assertEqual(a1["policy_no"], "651600603")
        self.assertEqual(a1["customer_name"], "Hülya Yıldız")
        self.assertEqual(a1["tc_no"], "527******40")
        self.assertEqual(a1["plate_no"], "34 KBG 548")
        self.assertEqual(a1["ruhsat_no"], "GV443312")
        self.assertEqual(a1["chassis_no"], "VR3EFYHT2RJ563791")
        self.assertEqual(a1["engine_no"], "10Q4EU0319742")
        self.assertEqual(a1["issue_date"], "2026-03-04")
        self.assertEqual(a1["end_date"], "2027-03-04")
        self.assertAlmostEqual(a1["premium"], 18335.12)

        # 5. Sompo Kasko Teklifi (maskeli isim, seyahat kelimesi & broker tel tuzakları)
        sompo_kasko = """
        GENİŞLETİLMİŞ FULL KASKO SİGORTA TEKLİFİ
        MÜŞTERİ NO   ACENTE NO   POLİÇE NO   EK NO   YENİLEME NO   BAŞLANGIÇ TARİHİ   BİTİŞ TARİHİ   SÜRE
        83531934     700018      307000207702952   0   0   02/02/2026   02/02/2027   365 Gün
        Sigorta Şirketi Ünvanı : SOMPO SİGORTA A.Ş.
        Acente Adı/Ünvanı : SİGORTAM.NET SİGORTA VE REASÜRANS BROKERLİK HİZMETLERİ A.Ş.
        Sigortalı Adı Soyadı / Ünvanı : İB**** GÜ****
        TC Kimlik Numarası : 53*******68
        Marka : CITROEN   Tip : BERLINGO SHINE 1.5   Model : 2022   Plaka No : 34 FVC295
        BRÜT PRİM : 11,519.75 TL
        Tel : 216 6365656A.Ş.
        Araçta seyahat eden kişiler için ferdi kaza teminatı vardır.
        """
        sk = parse_policy_text(sompo_kasko)
        self.assertEqual(sk["insurance_company"], "Sompo Sigorta")
        self.assertEqual(sk["policy_type"], "Kasko")
        self.assertEqual(sk["policy_no"], "307000207702952")
        self.assertEqual(sk["customer_name"], "İb**** Gü****")
        self.assertEqual(sk["tc_no"], "53*******68")
        self.assertEqual(sk["phone"], "")
        self.assertEqual(sk["plate_no"], "34 FVC 295")
        self.assertEqual(sk["issue_date"], "2026-02-02")
        self.assertEqual(sk["end_date"], "2027-02-02")
        self.assertAlmostEqual(sk["premium"], 11519.75)

        # 6. Sompo Trafik Poliçesi
        sompo_trafik = """
        SOMPO SİGORTA TRAFİK SİGORTA POLİÇESİ
        MÜŞTERİ NO   ACENTE NO   POLİÇE NO   EK NO   YENİLEME NO   BAŞLAMA TARİHİ   BİTİŞ TARİHİ   SÜRE
        8879961272   412883      311000538997370   0   0   02/02/2026   02/02/2027   365 Gün
        ADI SOYADI / ÜNVANI : İBRAHİM SEMİH GÜLER
        TC KİMLİK NO : 53*******68
        Marka/Tip : CITROEN BERLINGO SHINE   Model : 2022
        Plaka No : 34 FVC295   Motor No : 10Q3EJ1604177   Şasi No : VR7EFYHZ3NN565480
        Toplam Net Prim : 11,947.31 TL   Toplam Brüt Prim : 13,381.00 TL
        """
        st = parse_policy_text(sompo_trafik)
        self.assertEqual(st["insurance_company"], "Sompo Sigorta")
        self.assertEqual(st["policy_type"], "Trafik Sigortası")
        self.assertEqual(st["policy_no"], "311000538997370")
        self.assertEqual(st["customer_name"], "İbrahim Semih Güler")
        self.assertEqual(st["plate_no"], "34 FVC 295")
        self.assertEqual(st["chassis_no"], "VR7EFYHZ3NN565480")
        self.assertEqual(st["engine_no"], "10Q3EJ1604177")
        self.assertAlmostEqual(st["premium"], 13381.00)

        # 7. AXA POS Tahsilat Makbuzu (CID +29 kaymalı subset font akışı)
        axa_cid_receipt = (
            "                                        326 7$+6ø/$7 0$.%8=8\n"
            "  Poliçe No              : 625953049                            Makbuz No        : 548750405\n"
            "  6LJRUWDOÕ              : ø60$ø/  *h/(5                        Tahsilat Tarihi  : 02.12.2025\n"
            "  Sigorta Ettiren        : ø60$ø/  *h/(5                        hU Q $GÕ         : (9ø0 32/ød(6ø\n"
            "  $;$ 6ø*257$ $ ù\n"
            "  3ULP 7XWDUÕ            : 13255,60.-TL                         Kart Sahibi      : ø%5$+ø0 6(0ø+ *h/(5\n"
        )
        ac = parse_policy_text(axa_cid_receipt)
        self.assertEqual(ac["insurance_company"], "AXA Sigorta")
        self.assertEqual(ac["policy_type"], "Konut Sigortası")
        self.assertEqual(ac["policy_no"], "625953049")
        self.assertEqual(ac["customer_name"], "İsmail Güler")
        self.assertEqual(ac["issue_date"], "2025-12-02")
        self.assertEqual(ac["end_date"], "2026-12-02")
        self.assertAlmostEqual(ac["premium"], 13255.60)

        # 8. Ray Sigorta Trafik (Büyük Mükellefler Vergi No + Tramer Belge tuzağı)
        ray_trafik = """
        RAY SİGORTA A.Ş.
        Vergi Dairesi : Büyük Mükellefler   Vergi No : 7340039798
        ZORUNLU MALİ SORUMLULUK AVANTAJ TRAFİK SİGORTA POLİÇESİ
        POLİÇE / YENİLEME NO : 1591050744 / 0   SİGORTALI / M.NO : 150761744
        SBM POLİÇE NO : 852630954
        ACENTE ADI : BEYLİK SİGORTA ARACI. HİZM. LTD. ŞTİ.   ACENTE TEL : 212-8538030
        BAŞLANGIÇ TARİHİ : 21/07/2026   BİTİŞ TARİHİ : 21/07/2027
        AD SOYAD / ÜNVAN : İBRAHİM SEMİH GÜLER   T.C. KİMLİK NO :5 ********* 8
        KULLANIM TARZI : MOTOSİKLET   PLAKA NO : 34 NME072   ŞASİ NO : ZDCJF90A0RF191955
        MARKASI : MOTORSIKLET   MOTOR NO : JF90E1222718
        TİPİ : HONDA SH125i   MODELİ : 2025
        EGM MARKA : HONDA   EGM ARAÇ CİNSİ : MOTOSİKLET
        TRAMER BELGE NO :   TRAMER BELGE TARİHİ :
        TARİFE BASAMAK KODU : 5   BRÜT PRİM : 6,840.37
        """
        ry = parse_policy_text(ray_trafik)
        self.assertEqual(ry["insurance_company"], "Ray Sigorta")
        self.assertEqual(ry["policy_type"], "Trafik Sigortası")
        self.assertEqual(ry["policy_no"], "1591050744")
        self.assertEqual(ry["customer_name"], "İbrahim Semih Güler")
        self.assertEqual(ry["tc_no"], "5*********8")
        self.assertEqual(ry["plate_no"], "34 NME 072")
        self.assertEqual(ry["ruhsat_no"], "")
        self.assertEqual(ry["chassis_no"], "ZDCJF90A0RF191955")
        self.assertEqual(ry["engine_no"], "JF90E1222718")
        self.assertEqual(ry["vehicle_info"], "HONDA SH125i (2025)")
        self.assertEqual(ry["issue_date"], "2026-07-21")
        self.assertEqual(ry["end_date"], "2027-07-21")
        self.assertAlmostEqual(ry["premium"], 6840.37)

        # 9. Hepiyi Sigorta Kasko ('DASK ADR KOD' adres satırı & '034 FVC295' plakası)
        hepiyi_kasko = """
        HEPİYİ PREMİUM GENİŞLETİLMİŞ KASKO SİGORTA POLİÇESİ
        Müşteri No   Acente No   Poliçe No   Zeyil No   Tanzim Tarihi   Başlama Tarihi   Bitiş Tarihi   Gün
        19063218     403497      351000103355934   0   19/01/2026   02/02/2026   02/02/2027   365
        Sigorta Şirketi : HEPİYİ SİGORTA A.Ş.
        Sigortalı Adı Soyadı/Ünvanı : İBRAHİM SEMİH GÜLER
        Kimlik Numarası : *******7268
        Sigortalı Adresi : BARIŞ MH KARDELEN SK. NO 4 DR 3 DASK ADR KOD 2305919371
        Plaka : 034 FVC295   Marka : CITROEN
        Tipi : BERLINGO SHINE 1.5 BLUEHDI 130 S&S EAT8   Model Yılı : 2022
        Brüt prim : 9,385.92 TL   1. TAKSİT 19/01/2026 9,385.92 TL
        """
        hp = parse_policy_text(hepiyi_kasko)
        self.assertEqual(hp["insurance_company"], "Hepiyi Sigorta")
        self.assertEqual(hp["policy_type"], "Kasko")
        self.assertEqual(hp["policy_no"], "351000103355934")
        self.assertEqual(hp["customer_name"], "İbrahim Semih Güler")
        self.assertEqual(hp["tc_no"], "*******7268")
        self.assertEqual(hp["plate_no"], "34 FVC 295")
        self.assertEqual(hp["issue_date"], "2026-02-02")
        self.assertEqual(hp["end_date"], "2027-02-02")
        self.assertAlmostEqual(hp["premium"], 9385.92)

    def test_qr_parser_and_whatsapp_cleaner(self):
        qr_data = parse_ruhsat_qr("PLAKA:34ABC123|SERI:AA123456|AD SOYAD:İBRAHİM IŞIK|TCKN:10000000146")
        self.assertEqual(qr_data["first_name"], "İbrahim")
        self.assertEqual(qr_data["last_name"], "Işık")
        self.assertEqual(qr_data["plate_no"], "34ABC123")
        self.assertEqual(qr_data["ruhsat_no"], "AA123456")
        self.assertEqual(clean_phone_for_whatsapp("0532 123 45 67"), "905321234567")
        self.assertEqual(normalize_payment_type("credit_card"), "card")
        self.assertEqual(normalize_payment_type("bank_transfer"), "transfer")

    def test_calendar_months_and_tckn_validation(self):
        months = last_n_calendar_months(6, datetime(2026, 3, 31))
        self.assertEqual(months, [(2025, 10), (2025, 11), (2025, 12), (2026, 1), (2026, 2), (2026, 3)])
        self.assertTrue(validate_tc_or_vkn("")[0])
        self.assertTrue(validate_tc_or_vkn("10000000146")[0])
        self.assertFalse(validate_tc_or_vkn("10000000147")[0])
        self.assertTrue(validate_tc_or_vkn("1234567890")[0])
        self.assertEqual(tr_lower("İSTANBUL IĞDIR"), "istanbul ığdır")
        self.assertEqual(title_case_tr("İSMAİL ÇAĞRI IŞIK"), "İsmail Çağrı Işık")
        self.assertEqual(format_currency(106000.5), "₺ 106.000,50")
        self.assertEqual(format_currency(250.0, "EUR"), "€ 250,00")

    def test_pdf_templates_and_theme_tokens(self):
        prof = {"agency_name": "Anadolu KCM Acente", "phone": "0212 555 44 33", "levha_no": "T12345"}
        html = build_customer_statement_html("<script>x</script>", [], 500.0, 500.0, agency_profile=prof)
        self.assertIn("&lt;script&gt;x&lt;/script&gt;", html)
        self.assertIn("Anadolu KCM Acente", html)
        self.assertIn("₺ 0,00 (Kapalı)", html)

        glob_html = build_global_transactions_html([], 0.0, 1250.0, agency_profile=prof)
        self.assertIn("₺ 1.250,00 (Borç)", glob_html)

        ren_html = build_renewals_pdf_html("Vade Listesi", [], agency_profile=prof)
        self.assertIn("Vade Listesi", ren_html)

        rep_html = build_production_report_html(2026, "Kasım", {"companies": [], "types": []}, agency_profile=prof)
        self.assertIn("ANADOLU KCM ACENTE", rep_html)

        self.assertNotIn("#0d1117", DARK_QSS.lower())
        self.assertNotIn("#161b22", DARK_QSS.lower())
        self.assertEqual(set(DARK_TOKENS.keys()), set(LIGHT_TOKENS.keys()))
        self.assertEqual(LIGHT_TOKENS["sidebar_bg"], "#E8ECF2")
        self.assertEqual(DARK_TOKENS["sidebar_bg"], "#070D16")
        self.assertEqual(LIGHT_TOKENS["sidebar_active_text"], "#0F4C81")
        self.assertEqual(DARK_TOKENS["sidebar_active_text"], "#FFFFFF")

    def test_all_python_files_ast_and_svg_icons_exist(self):
        icons_path = os.path.join(BASE_DIR, "ui", "icons.py")
        with open(icons_path, "r", encoding="utf-8") as f:
            defined_icons = set(re.findall(r'"([a-z0-9_]+)"\s*:', f.read()))

        py_files = [
            p for p in glob.glob(os.path.join(BASE_DIR, "**", "*.py"), recursive=True)
            if ".venv" not in p and "venv" not in p
        ]
        self.assertGreaterEqual(len(py_files), 28)

        for p in py_files:
            with open(p, "r", encoding="utf-8") as f:
                src = f.read()
            tree = ast.parse(src, filename=p)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("get_icon", "get_pixmap"):
                    if node.args and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                        icon_key = node.args[0].value
                        self.assertIn(icon_key, defined_icons, f"Eksik SVG ikon adı '{icon_key}' ({p}:{node.lineno})")


@unittest.skipUnless(HAS_PYQT6, "PyQt6 bu Python ortamında kurulu değil")
class HeadlessUITests(unittest.TestCase):
    def test_main_window_7_tabs_currency_settings_and_dialogs(self):
        from PIL import Image
        import cv2
        import pypdf
        from ui.dialogs import (
            CustomerDialog,
            TransactionDialog,
            ExternalPolicyDialog,
            FilterWizardDialog,
            WhatsAppDialog,
            NotificationPopup,
            CommandPaletteDialog,
            InstallmentsDialog,
            PinLockDialog,
        )
        from ui.main_window import MainWindow
        from ui.widgets import fade_in_widget, animate_progress_bar
        from PyQt6 import QtCore

        self.assertIsNotNone(cv2.__version__)
        self.assertIsNotNone(pypdf.__version__)

        with tempfile.TemporaryDirectory() as tmp:
            rgba_path = os.path.join(tmp, "blank_rgba.png")
            Image.new("RGBA", (120, 120), (255, 255, 255, 255)).save(rgba_path)
            val, err = read_qr_from_image(rgba_path)
            self.assertIsNone(val)
            self.assertIsNotNone(err)

        db = Database(":memory:")
        db.set_manual_exchange_rate("EUR", 38.5)
        db.set_setting("monthly_target", "100000")
        cid = db.add_customer("Selin", "Kaya", "", "05321234567", "", "", -400.0, "34 SLN 10")
        tx_id = db.add_transaction(
            cid, 4500, "Trafik", "expense", "card",
            policy_type="Trafik Sigortası", insurance_company="HDI Sigorta",
            end_date="2026-12-01", installment_count=2
        )

        win = MainWindow(db=db)
        self.assertEqual(win.tabs.count(), 7)
        self.assertTrue(win.tabs.tabBar().isHidden())

        # Swiss Ledger Sidebar daraltma / genişletme & TCMB ticker kontrolü
        self.assertIn("EUR 38.50", win.tcmb_chips["EUR"].text())
        was_collapsed = win.sidebar_nav.collapsed
        win.sidebar_nav.toggle_collapsed()
        self.assertEqual(win.sidebar_nav.collapsed, not was_collapsed)
        self.assertEqual(win.sidebar_nav.width(), 64 if win.sidebar_nav.collapsed else 228)
        win.sidebar_nav.set_collapsed(False)

        # Sidebar sayfa geçişi & Ayarlar dikey kategori listesi
        win.sidebar_nav._on_nav_clicked(6)
        self.assertEqual(win.tabs.currentIndex(), 6)
        self.assertEqual(win.page_title_lbl.text(), "Ayarlar")
        self.assertEqual(win.settings_nav_list.count(), 5)
        win.settings_nav_list.setCurrentRow(2)
        self.assertEqual(win.settings_stack.currentIndex(), 2)
        win.sidebar_nav._on_nav_clicked(0)

        # Yerel QPainter grafik bileşenlerinin offscreen çizimi & EmptyState geçişleri
        self.assertFalse(win.chart_company.grab().isNull())
        self.assertFalse(win.chart_monthly.grab().isNull())
        self.assertEqual(win.cust_table_stack.currentIndex(), 0)
        win.search.setText("olmayan_musteri_xyz_999")
        self.assertEqual(win.cust_table_stack.currentIndex(), 1)
        win.search.clear()
        self.assertEqual(win.cust_table_stack.currentIndex(), 0)

        # Animasyon yardımcıları: fade_in bitince GraphicsEffect temizlenir, progress bar hedefe ulaşır
        fade_anim = fade_in_widget(win.tabs.widget(0), duration_ms=40, force=True)
        prog_anim = animate_progress_bar(win.target_progress, 82, duration_ms=40, force=True)
        self.assertIsNotNone(fade_anim)
        self.assertIsNotNone(prog_anim)
        loop = QtCore.QEventLoop()
        done_count = [0]
        def _mark_done():
            done_count[0] += 1
            if done_count[0] >= 2:
                loop.quit()
        fade_anim.finished.connect(_mark_done)
        prog_anim.finished.connect(_mark_done)
        QtCore.QTimer.singleShot(1000, loop.quit)
        loop.exec()
        self.assertIsNone(win.tabs.widget(0).graphicsEffect())
        self.assertEqual(win.target_progress.value(), 82)

        # Toast & Müşteri sekmesinde sıfır satır içi CSS kontrolü
        for rel_p in (os.path.join("ui", "widgets", "toast.py"), os.path.join("ui", "tabs", "customers_tab.py")):
            with open(os.path.join(BASE_DIR, rel_p), "r", encoding="utf-8") as f:
                self.assertNotIn("setStyleSheet", f.read(), f"{rel_p} içinde satır içi setStyleSheet olmamalı")

        initial_mode = win.is_dark_mode
        win.toggle_theme()
        self.assertEqual(win.is_dark_mode, not initial_mode)

        c_dlg = CustomerDialog(win, customer={"first_name": "Selin", "last_name": "Kaya", "debt": -400.0})
        self.assertEqual(c_dlg.get_data()["debt"], -400.0)

        # TransactionDialog döviz seçimi + Segmentli mod gizleme davranışı
        tx_dlg = TransactionDialog(win, customer_id=cid, default_plate="34 SLN 10")
        self.assertFalse(tx_dlg.policy_card.isHidden())
        self.assertFalse(tx_dlg.qr_box.isHidden())
        tx_dlg.mode_segment.set_current_data("income", emit=True)
        self.assertTrue(tx_dlg.policy_card.isHidden())
        self.assertTrue(tx_dlg.qr_box.isHidden())
        self.assertFalse(tx_dlg.target_policy_card.isHidden())
        tx_dlg.mode_segment.set_current_data("expense", emit=True)
        self.assertFalse(tx_dlg.policy_card.isHidden())
        self.assertTrue(tx_dlg.target_policy_card.isHidden())

        tx_inc_dlg = TransactionDialog(win, customer_id=cid, initial_mode="income", preselected_policy_id=tx_id)
        self.assertFalse(tx_inc_dlg.target_policy_card.isHidden())
        self.assertEqual(tx_inc_dlg.linked_policy_combo.currentData(), tx_id)
        self.assertAlmostEqual(tx_inc_dlg.amount.value(), 4500.0)
        self.assertEqual(tx_inc_dlg.get_data()["parent_transaction_id"], tx_id)

        self.assertEqual(tx_dlg.currency_combo.currentData(), "TRY")
        eur_idx = tx_dlg.currency_combo.findData("EUR")
        tx_dlg.currency_combo.setCurrentIndex(eur_idx)
        tx_dlg.amount.setValue(100.0)
        tx_out = tx_dlg.get_data()
        self.assertEqual(tx_out["currency"], "EUR")
        self.assertAlmostEqual(tx_out["original_amount"], 100.0)
        self.assertAlmostEqual(tx_out["exchange_rate"], 38.5)
        self.assertAlmostEqual(tx_out["amount"], 3850.0)

        win.resize(1200, 800)
        t1 = win.toast.show("Birinci bildirim", toast_type="info", duration_ms=0)
        t2 = win.toast.show("İkinci bildirim", toast_type="success", duration_ms=0)
        self.assertNotEqual(t1.y(), t2.y())
        t1.close_toast()
        t2.close_toast()

        ep_dlg = ExternalPolicyDialog(win, initial_pdf_data={"customer_name": "Ali Veli", "notes": "Test Notu", "currency": "EUR", "premium": 200.0})
        self.assertIsNotNone(ep_dlg.notes.parentWidget())
        self.assertEqual(ep_dlg.get_data()["notes"], "Test Notu")
        self.assertEqual(ep_dlg.get_data()["currency"], "EUR")
        self.assertAlmostEqual(ep_dlg.get_data()["premium"], 7700.0)

        start_d = datetime(2026, 1, 15)
        end_d = datetime(2026, 2, 20)
        fw_dlg = FilterWizardDialog(win, current_filters={"start_date": start_d, "end_date": end_d, "preset": "custom"})
        restored = fw_dlg.get_filters()
        self.assertEqual(restored["start_date"], start_d)
        self.assertEqual(restored["end_date"], end_d)

        wa_dlg = WhatsAppDialog(win, customer_name="Selin Kaya", phone="05321234567", debt_str="₺ 0,00", has_debt=False)
        self.assertEqual(wa_dlg.tmpl_combo.currentData(), "bilgi_mesaji")

        inst_dlg = InstallmentsDialog(win, db=db, transaction_id=tx_id)
        self.assertEqual(inst_dlg.table.rowCount(), 2)
        self.assertEqual(inst_dlg.payments_table.rowCount(), 0)
        first_inst_id = db.get_installments(transaction_id=tx_id)[0][0]
        self.assertTrue(db.mark_installment_paid(first_inst_id, create_income_tx=True, payment_type="card"))
        inst_dlg._load_rows()
        self.assertEqual(inst_dlg.payments_table.rowCount(), 1)
        self.assertEqual(len(db.get_policy_collections(tx_id)), 1)

        db.set_setting("pin_hash", hash_pin("4321"))
        pin_dlg = PinLockDialog(win, db=db, is_dark=win.is_dark_mode)
        pin_dlg.pin_edit.setText("4321")
        pin_dlg._verify()
        self.assertEqual(pin_dlg.result(), QtWidgets.QDialog.DialogCode.Accepted)

        navigated = []
        np_dlg = NotificationPopup(win, notifications=db.get_all_notifications(365), on_navigate=lambda item: navigated.append(item))
        self.assertIsNotNone(np_dlg)

        cp_dlg = CommandPaletteDialog(win, db=db)
        cp_dlg._perform_search("> ayarlar")
        self.assertGreaterEqual(cp_dlg.result_list.count(), 1)

        # Kişiye özel PDF arşivi: Müşteri kartında listeleme + TransactionDialog PDF bağlama
        with tempfile.TemporaryDirectory() as pdf_tmp:
            sample_pdf = os.path.join(pdf_tmp, "selin_kasko.pdf")
            writer = pypdf.PdfWriter()
            writer.add_blank_page(width=200, height=200)
            with open(sample_pdf, "wb") as f:
                writer.write(f)

            pdf_tx_dlg = TransactionDialog(
                win, customer_id=cid, default_plate="34 SLN 10",
                initial_pdf_path=sample_pdf, show_scan_popup=False,
            )
            self.assertEqual(pdf_tx_dlg.get_data()["source_pdf_path"], sample_pdf)
            self.assertFalse(pdf_tx_dlg.pdf_open_btn.isHidden())
            self.assertFalse(pdf_tx_dlg.pdf_clear_btn.isHidden())

            db.add_customer_document(
                cid, sample_pdf, title="[34 SLN 10] Trafik Sigortası",
                transaction_id=tx_id, plate_no="34 SLN 10", policy_type="Trafik Sigortası",
            )
            win._update_customer_detail_card(cid)
            self.assertEqual(win.cd_pdfs_table.rowCount(), 1)
            self.assertEqual(win.cd_bottom_seg._buttons[2].text(), "PDF Arşivi (1)")

            # Müşteri seçicisiz (sürükle-bırak akışı) TransactionDialog kontrolleri
            smart_dlg = TransactionDialog(
                win, customer_id=None, initial_pdf_path=sample_pdf,
                show_scan_popup=False, allow_customer_selection=True,
                matched_info="Test Otomatik Eşleşme",
            )
            self.assertFalse(smart_dlg.customer_select_card.isHidden())
            self.assertFalse(smart_dlg.archive_only_btn.isHidden())
            self.assertFalse(smart_dlg.route_external_btn.isHidden())
            c_idx = smart_dlg.customer_selector_combo.findData(cid)
            self.assertGreaterEqual(c_idx, 1)
            smart_dlg.customer_selector_combo.setCurrentIndex(c_idx)
            self.assertEqual(smart_dlg.customer_id, cid)

            # Dış poliçe kaydı da ekleyip tüm ekran ve tablo yerleşim sınırlarını doğrula
            db.add_external_policy(
                "Mehmet Demir", "12345678901", "05320001122", "34 EXT 99",
                "", "", "AXA Sigorta", "Kasko", "998877",
                "2026-01-01", "2026-12-10", 15000.0, ""
            )
            win.load_all_transactions()
            win.load_renewals()
            win.load_external_policies()
            win.load_dashboard_data()
            win.select_customer_in_table(cid)

            from ui.icons import SVG_PATHS, get_pixmap
            from ui.widgets import ResponsiveToolbar
            app = QtWidgets.QApplication.instance()

            # 1. Her SVG ikonu görünür piksel üretmeli (sıfır alanlı çizgi hatası olmamalı)
            for icon_key in SVG_PATHS:
                img = get_pixmap(icon_key, "#0F4C81", 17).toImage()
                alpha_px = sum(
                    1
                    for x in range(img.width())
                    for y in range(img.height())
                    if img.pixelColor(x, y).alpha() > 10
                )
                self.assertGreater(alpha_px, 10, f"Boş render veren SVG ikon: {icon_key}")

            # 2. Hem geniş (1280x800) hem dar (960x680) pencerede butonlar, tablolar ve mnemonic & kontrolü
            for w_size in ((1280, 800), (960, 680)):
                win.resize(*w_size)
                win.show()
                inst_dlg.show()
                smart_dlg.show()
                app.processEvents()

                for container in (win, inst_dlg, smart_dlg):
                    for btn in container.findChildren(QtWidgets.QPushButton):
                        self.assertIsNone(
                            re.search(r"(?<!&)&(?!&)", btn.text()),
                            f"Kaçırılmamış tek & kısayolu: {type(container).__name__} -> {btn.text()!r}",
                        )

                for host, tbl_name in (
                    (win, "cd_pdfs_table"),
                    (win, "transaction_table"),
                    (win, "renewal_table"),
                    (win, "ext_table"),
                    (win, "dash_renewals_table"),
                    (inst_dlg, "payments_table"),
                    (inst_dlg, "table"),
                ):
                    tbl = getattr(host, tbl_name)
                    for r_idx in range(tbl.rowCount()):
                        for c_idx in range(tbl.columnCount()):
                            cw = tbl.cellWidget(r_idx, c_idx)
                            if cw is not None:
                                sh = cw.sizeHint()
                                self.assertLessEqual(
                                    sh.width(), tbl.columnWidth(c_idx),
                                    f"{tbl_name} ({r_idx},{c_idx}) yatay taşma @ {w_size}: "
                                    f"hint={sh.width()} col={tbl.columnWidth(c_idx)}"
                                )
                                self.assertLessEqual(
                                    sh.height(), tbl.rowHeight(r_idx),
                                    f"{tbl_name} ({r_idx},{c_idx}) dikey taşma @ {w_size}: "
                                    f"hint={sh.height()} row={tbl.rowHeight(r_idx)}"
                                )

                # Aktif ResponsiveToolbar içindeki görünür butonlar toolbar sınırlarını aşmamalı ve dikeyde boşluk yutmamalı
                win.sidebar_nav._on_nav_clicked(1)
                app.processEvents()
                for tb in win.findChildren(ResponsiveToolbar):
                    if tb.isVisible() and tb.width() > 0:
                        max_bottom = 0
                        for child in tb.findChildren(QtWidgets.QWidget, options=QtCore.Qt.FindChildOption.FindDirectChildrenOnly):
                            if not child.isHidden():
                                g = child.geometry()
                                max_bottom = max(max_bottom, g.bottom() + 1)
                                self.assertGreaterEqual(g.x(), 0)
                                self.assertLessEqual(
                                    g.right() + 1, tb.width(),
                                    f"Toolbar taşması @ {w_size}: child={g} tb_w={tb.width()}"
                                )
                        if max_bottom > 0:
                            self.assertLessEqual(
                                tb.height(), max_bottom + 4,
                                f"Toolbar gereksiz dikey boşluk kaplıyor @ {w_size}: h={tb.height()} max_bottom={max_bottom}"
                            )

        win.close()


if __name__ == "__main__":
    unittest.main()
