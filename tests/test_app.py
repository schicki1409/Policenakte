import asyncio
import json
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException, UploadFile
from PIL import Image
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from starlette.responses import Response
from starlette.requests import Request

from app import (
    AdminAuditLog,
    Base,
    DocumentAnalysis,
    Policy,
    PolicyAccess,
    PolicyChange,
    PolicyDocument,
    PaymentReminder,
    User,
    add_policy_share,
    add_policy_document,
    add_months,
    admin_dashboard,
    admin_users_page,
    analyze_new_policy_document,
    annual_cost,
    app,
    add_security_headers,
    cancellation_date,
    contract_review_page,
    tutorial_page,
    complete_tutorial,
    TUTORIAL_VERSION,
    TUTORIAL_STEPS,
    due_contract_policies,
    review_contract,
    confirm_ocr_document,
    change_password,
    create_local_user,
    cost_overview,
    create_policy,
    delete_policy,
    delete_policy_document,
    edit_policy_document_page,
    update_policy_document_details,
    change_history,
    document_mime_type,
    extract_document_text,
    extract_policy_fields,
    export_policy,
    send_due_payment_reminders,
    update_policy_reminders,
    dashboard,
    find_user_for_login,
    get_current_user,
    family_overview,
    find_duplicate_policy_pairs,
    normalize_duplicate_value,
    policies_page,
    get_policy,
    delete_policy_share,
    group_documents_by_document_date,
    next_payment_dates,
    new_policy_page,
    policy_detail,
    policy_change_history,
    scheduled_payment_dates,
    register_page,
    reset_user_password,
    save_user_settings,
    should_redirect_to_login,
    user_settings_page,
    toggle_user_active,
    suggest_document_type,
    summarize_ocr_text,
    validate_category,
    resolve_category,
    validate_provider_domain,
    validate_share_percentage,
    update_policy_share,
    update_policy,
    update_user_role,
    policy_participant_costs,
    unique_export_filename,
    login,
    hash_password,
    verify_password,
    validate_username,
    user_policy_cost_shares,
)


class PolicyCalculationsTest(unittest.TestCase):
    def make_policy(self, **values):
        defaults = dict(
            name="Test",
            provider="Test",
            premium_amount=Decimal("12.50"),
            premium_frequency="monthly",
            cancellation_notice_days=30,
        )
        defaults.update(values)
        return Policy(**defaults)

    def test_annual_cost_converts_recurring_frequency(self):
        self.assertEqual(annual_cost(self.make_policy()), Decimal("150.00"))

    def test_one_time_payment_is_not_in_recurring_annual_total(self):
        policy = self.make_policy(premium_frequency="once")
        self.assertEqual(annual_cost(policy), Decimal("0"))

    def test_cancellation_date_uses_notice_period(self):
        policy = self.make_policy(end_date=date(2027, 5, 31))
        self.assertEqual(cancellation_date(policy), date(2027, 5, 1))

    def test_category_accepts_a_listed_insurance_type(self):
        self.assertEqual(validate_category("Hausratversicherung"), "Hausratversicherung")

    def test_category_accepts_custom_insurance_type(self):
        self.assertEqual(validate_category("  Eigene Versicherung  "), "Eigene Versicherung")
        self.assertEqual(resolve_category("__custom__", "  Eigene Versicherung  "), "Eigene Versicherung")
        with self.assertRaises(HTTPException):
            resolve_category("__custom__", " ")

    def test_category_rejects_too_long_custom_value(self):
        with self.assertRaises(HTTPException):
            validate_category("x" * 101)

    def test_duplicate_detection_normalizes_provider_and_policy_number(self):
        self.assertEqual(normalize_duplicate_value(" HÜ-K 123 "), "huk123")
        first = self.make_policy(
            name="Erste Police",
            provider=" HUK-Coburg ",
            policy_number=" AB-123 ",
        )
        second = self.make_policy(
            name="Zweite Police",
            provider="huk coburg",
            policy_number="ab123",
        )
        pairs = find_duplicate_policy_pairs([first, second])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].reason, "Gleiche Versicherungsnummer")

        different = self.make_policy(
            name="Andere Police",
            provider="HUK Coburg",
            policy_number="XY-999",
        )
        self.assertEqual(find_duplicate_policy_pairs([first, different]), [])

    def test_duplicate_detection_uses_name_and_start_date_only_without_numbers(self):
        first = self.make_policy(
            name="Hausrat",
            provider="Beispiel",
            policy_number="",
            start_date=date(2026, 1, 1),
        )
        second = self.make_policy(
            name=" hausrat ",
            provider=" beispiel ",
            policy_number="123",
            start_date=date(2026, 1, 1),
        )
        pairs = find_duplicate_policy_pairs([first, second])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].reason, "Gleicher Name und Vertragsbeginn")

        second.start_date = date(2026, 2, 1)
        self.assertEqual(find_duplicate_policy_pairs([first, second]), [])

    def test_duplicate_detection_marks_same_category_with_aliases(self):
        first = self.make_policy(
            name="Hausrat eins",
            provider="Versicherer A",
            policy_number="1",
            category="Hausratversicherung",
        )
        second = self.make_policy(
            name="Hausrat zwei",
            provider="Versicherer B",
            policy_number="2",
            category="Hausrat",
        )
        pairs = find_duplicate_policy_pairs([first, second])
        self.assertEqual(len(pairs), 1)
        self.assertEqual(pairs[0].reason, "Gleiche Versicherungsart")

        second.category = "Kfz-Versicherung"
        self.assertEqual(find_duplicate_policy_pairs([first, second]), [])

    def test_provider_domain_normalizes_url_and_accepts_empty_value(self):
        self.assertEqual(validate_provider_domain(" HTTPS://www.Beispiel.de/ "), "www.beispiel.de")
        self.assertIsNone(validate_provider_domain(" "))

    def test_provider_domain_rejects_paths_ips_and_local_domains(self):
        for value in ("beispiel.de/kontakt", "beispiel.de:", "127.0.0.1", "localhost.local"):
            with self.subTest(value=value), self.assertRaises(HTTPException):
                validate_provider_domain(value)

    def test_monthly_payment_schedule_clamps_short_months_to_anchor_day(self):
        policy = self.make_policy(start_date=date(2027, 1, 31), premium_frequency="monthly")
        self.assertEqual(add_months(date(2027, 1, 31), 1), date(2027, 2, 28))
        self.assertEqual(scheduled_payment_dates(policy, date(2027, 2, 1)), [date(2027, 2, 28)])
        self.assertEqual(scheduled_payment_dates(policy, date(2027, 3, 1)), [date(2027, 3, 31)])

    def test_quarterly_schedule_and_one_time_payment(self):
        quarterly = self.make_policy(start_date=date(2027, 1, 15), premium_frequency="quarterly")
        self.assertEqual(scheduled_payment_dates(quarterly, date(2027, 4, 1)), [date(2027, 4, 15)])
        self.assertEqual(scheduled_payment_dates(quarterly, date(2027, 5, 1)), [])
        once = self.make_policy(start_date=date(2027, 4, 15), premium_frequency="once")
        self.assertEqual(scheduled_payment_dates(once, date(2027, 4, 1)), [date(2027, 4, 15)])

    def test_upcoming_payments_returns_next_dates_from_today(self):
        policy = self.make_policy(start_date=date(2027, 1, 15), premium_frequency="monthly")
        self.assertEqual(
            next_payment_dates(policy, date(2027, 2, 1), 3),
            [date(2027, 2, 15), date(2027, 3, 15), date(2027, 4, 15)],
        )

    def test_upcoming_payments_respect_contract_end_and_one_time_date(self):
        policy = self.make_policy(
            start_date=date(2027, 1, 15),
            end_date=date(2027, 2, 15),
            premium_frequency="monthly",
        )
        self.assertEqual(next_payment_dates(policy, date(2027, 1, 1), 5), [date(2027, 1, 15), date(2027, 2, 15)])
        once = self.make_policy(start_date=date(2027, 5, 1), premium_frequency="once")
        self.assertEqual(next_payment_dates(once, date(2027, 4, 1), 5), [date(2027, 5, 1)])

    def test_document_types_map_to_inline_preview_mime_types(self):
        self.assertEqual(document_mime_type("policy.pdf"), "application/pdf")
        self.assertEqual(document_mime_type("scan.jpg"), "image/jpeg")
        with self.assertRaises(HTTPException):
            document_mime_type("unknown.txt")

    def make_request(self, path, *, accept="text/html", method="GET", session=None):
        return Request(
            {
                "type": "http",
                "method": method,
                "path": path,
                "headers": [(b"accept", accept.encode())],
                "query_string": b"",
                "session": session or {},
            }
        )

    def test_browser_navigation_without_session_redirects_to_login(self):
        self.assertFalse(should_redirect_to_login(self.make_request("/")))
        self.assertTrue(should_redirect_to_login(self.make_request("/policies/1/document/preview")))

    def test_login_redirect_skips_public_pages_static_assets_and_api_requests(self):
        self.assertFalse(should_redirect_to_login(self.make_request("/login")))
        self.assertFalse(should_redirect_to_login(self.make_request("/register")))
        self.assertFalse(should_redirect_to_login(self.make_request("/static/style.css")))
        self.assertFalse(should_redirect_to_login(self.make_request("/", accept="application/json")))
        self.assertFalse(should_redirect_to_login(self.make_request("/", session={"user_id": 1})))

    def test_guest_visiting_protected_route_is_redirected_to_login(self):
        async def get_response():
            messages = []
            received_request = False

            async def receive():
                nonlocal received_request
                if received_request:
                    return {"type": "http.disconnect"}
                received_request = True
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                messages.append(message)

            await app(
                {
                    "type": "http",
                    "asgi": {"version": "3.0"},
                    "http_version": "1.1",
                    "method": "GET",
                    "scheme": "http",
                    "path": "/policies",
                    "raw_path": b"/policies",
                    "query_string": b"",
                    "root_path": "",
                    "headers": [
                        (b"host", b"testserver"),
                        (b"accept", b"text/html"),
                    ],
                    "client": ("testclient", 50000),
                    "server": ("testserver", 80),
                },
                receive,
                send,
            )
            return messages

        messages = asyncio.run(get_response())
        response = messages[0]
        self.assertEqual(response["status"], 303)
        self.assertIn((b"location", b"/login"), response["headers"])

    def test_guest_start_page_offers_registration_and_login(self):
        response = dashboard(self.make_request("/"), current_user=None, db=None)
        self.assertIn(b"Jetzt registrieren", response.body)
        self.assertIn(b"Ich habe bereits ein Konto", response.body)


class UserSettingsTest(unittest.TestCase):
    def make_request(self, path, *, session=None):
        return Request(
            {
                "type": "http",
                "method": "GET" if path == "/settings" else "POST",
                "path": path,
                "headers": [],
                "query_string": b"",
                "session": session or {},
            }
        )

    def test_registration_form_requires_full_name(self):
        response = register_page(self.make_request("/register"))
        self.assertIn(b'name="full_name" required', response.body)

    def test_settings_page_shows_current_name_and_theme_choice(self):
        request = self.make_request(
            "/settings",
            session={"csrf_token": "csrf", "user_theme": "dark"},
        )
        user = User(email="person@example.com", full_name="Ada Lovelace", theme="dark")

        response = user_settings_page(request, current_user=user)

        self.assertIn(b"value=\"Ada Lovelace\"", response.body)
        self.assertIn(b'value="dark" selected', response.body)
        self.assertIn(b"Systemeinstellung", response.body)

    def test_saving_settings_trims_name_and_updates_database_and_session(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine, expire_on_commit=False) as db:
            user = User(
                email="person@example.com",
                full_name="Old Name",
                theme="light",
                password_hash="hash",
                role="user",
            )
            db.add(user)
            db.commit()
            request = self.make_request(
                "/settings",
                session={"csrf_token": "csrf", "user_name": "Old Name", "user_theme": "light"},
            )

            response = save_user_settings(
                request,
                full_name="  Ada Lovelace  ",
                theme="dark",
                csrf="csrf",
                current_user=user,
                db=db,
            )

            self.assertEqual(response.headers["location"], "/settings?saved=1")
            self.assertEqual(user.full_name, "Ada Lovelace")
            self.assertEqual(user.theme, "dark")
            self.assertEqual(request.session["user_name"], "Ada Lovelace")
            self.assertEqual(request.session["user_theme"], "dark")
            db.refresh(user)
            self.assertEqual(user.full_name, "Ada Lovelace")
            self.assertEqual(user.theme, "dark")
        engine.dispose()

    def test_saving_settings_rejects_blank_names_and_unknown_themes(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            user = User(
                email="person@example.com",
                full_name="Ada Lovelace",
                theme="light",
                password_hash="hash",
                role="user",
            )
            db.add(user)
            db.commit()
            request = self.make_request("/settings", session={"csrf_token": "csrf"})

            for full_name, theme in (("  ", "light"), ("Ada Lovelace", "unknown")):
                with self.subTest(full_name=full_name, theme=theme), self.assertRaises(HTTPException) as error:
                    save_user_settings(
                        request,
                        full_name=full_name,
                        theme=theme,
                        csrf="csrf",
                        current_user=user,
                        db=db,
                    )
                self.assertEqual(error.exception.status_code, 400)
                self.assertEqual(user.full_name, "Ada Lovelace")
                self.assertEqual(user.theme, "light")
        engine.dispose()


class DocumentOcrTest(unittest.TestCase):
    def make_request(self, path, *, session=None):
        return Request(
            {
                "type": "http",
                "method": "POST",
                "path": path,
                "headers": [],
                "query_string": b"",
                "session": session or {"csrf_token": "csrf"},
            }
        )

    def test_document_type_suggestion_uses_local_keyword_rules(self):
        self.assertEqual(
            suggest_document_type("Ihre Beitragsrechnung für den Versicherungsvertrag"),
            "Beitragsrechnung",
        )
        self.assertEqual(
            suggest_document_type("Neue Beitragsrechnung für das Folgejahr"),
            "Neue Beitragsrechnung",
        )
        self.assertEqual(
            suggest_document_type("Wir bestätigen die Kündigung Ihres Vertrages."),
            "Kündigung",
        )
        self.assertEqual(
            suggest_document_type("Wir bestätigen die Kuendigung Ihres Vertrages."),
            "Kündigung",
        )
        self.assertEqual(
            suggest_document_type("Hausratversicherungsvertrag. Kündigungsfrist: 3 Monate."),
            "Police / Versicherungsvertrag",
        )
        self.assertEqual(
            suggest_document_type(
                "Versicherungsschein. Versicherungsbeitrag monatlich. Kündigungsfrist: 3 Monate."
            ),
            "Police / Versicherungsvertrag",
        )
        self.assertEqual(suggest_document_type("Unbekannter Text"), "Sonstiges")

    def test_summary_is_bounded_and_handles_empty_ocr_output(self):
        summary = summarize_ocr_text(
            "Beitragsrechnung für Ihre Versicherung vom 18.12.2026\n"
            "Der monatliche Beitrag beträgt 42,50 Euro.\n"
            "Bitte zahlen Sie bis zum angegebenen Fälligkeitstag."
        )
        self.assertIn("Beitragsrechnung", summary)
        self.assertLessEqual(len(summary), 600)
        self.assertIn("Kein lesbarer Text", summarize_ocr_text(""))

    def test_image_ocr_uses_local_tesseract_on_grayscale_pixels(self):
        with tempfile.TemporaryDirectory() as upload_dir:
            image_path = Path(upload_dir) / "scan.png"
            Image.new("RGB", (240, 120), color="white").save(image_path)
            with patch("app.pytesseract.image_to_string", return_value="Lokaler OCR Text") as ocr:
                self.assertEqual(extract_document_text(image_path), "Lokaler OCR Text")
            self.assertEqual(ocr.call_args.args[0].mode, "L")

    def test_uploaded_document_waits_for_review_before_entering_archive(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with tempfile.TemporaryDirectory() as upload_dir, Session(engine, expire_on_commit=False) as db:
            user = User(email="owner@example.com", password_hash="hash", role="user", is_verified=True)
            db.add(user)
            db.flush()
            policy = Policy(
                owner_id=user.id,
                name="Home",
                provider="Test",
                premium_amount=Decimal("100"),
                premium_frequency="annual",
                cancellation_notice_days=30,
            )
            db.add(policy)
            db.commit()
            request = self.make_request(f"/policies/{policy.id}/documents")
            upload = UploadFile(filename="rechnung.pdf", file=BytesIO(b"%PDF-test document"))

            with patch("app.UPLOAD_DIR", Path(upload_dir)), patch(
                "app.analyze_uploaded_document",
                return_value=DocumentAnalysis(
                    suggested_type="Beitragsrechnung",
                    summary="Beitragsrechnung für die Hausratversicherung.",
                ),
            ):
                response = asyncio.run(
                    add_policy_document(
                        policy.id,
                        request,
                        csrf="csrf",
                        document=upload,
                        current_user=user,
                        db=db,
                    )
                )

                self.assertEqual(response.status_code, 303)
                pending = db.query(PolicyDocument).one()
                self.assertFalse(pending.ocr_confirmed)
                self.assertEqual(pending.document_type, "Beitragsrechnung")

                review_page = policy_detail(policy.id, request, current_user=user, db=db)
                self.assertIn(b"Vorschlag: Beitragsrechnung", review_page.body)
                self.assertIn(b"Beitragsrechnung f\xc3\xbcr die Hausratversicherung", review_page.body)
                self.assertNotIn(b">2026</h3>", review_page.body)

                response = confirm_ocr_document(
                    policy.id,
                    pending.id,
                    request,
                    document_type="Police / Versicherungsvertrag",
                    document_date=date(2026, 12, 1),
                    summary="Geprüfte Zusammenfassung.",
                    csrf="csrf",
                    current_user=user,
                    db=db,
                )

                self.assertEqual(response.status_code, 303)
                db.refresh(pending)
                self.assertTrue(pending.ocr_confirmed)
                self.assertEqual(pending.document_type, "Police / Versicherungsvertrag")
                self.assertEqual(pending.document_date, date(2026, 12, 1))
                self.assertEqual(pending.summary, "Geprüfte Zusammenfassung.")
                archive_page = policy_detail(policy.id, request, current_user=user, db=db)
                self.assertIn(b">2026</h3>", archive_page.body)
                self.assertIn(f"/policies/{policy.id}/documents/{pending.id}/edit".encode(), archive_page.body)

                edit_page = edit_policy_document_page(
                    policy.id,
                    pending.id,
                    self.make_request(f"/policies/{policy.id}/documents/{pending.id}/edit"),
                    current_user=user,
                    db=db,
                )
                self.assertIn(b"Dokumentdetails bearbeiten", edit_page.body)
                response = update_policy_document_details(
                    policy.id,
                    pending.id,
                    self.make_request(f"/policies/{policy.id}/documents/{pending.id}/edit"),
                    document_type="Zahlungsnachweis",
                    document_date=date(2026, 12, 2),
                    summary="Nachträglich geändert.",
                    csrf="csrf",
                    current_user=user,
                    db=db,
                )
                self.assertEqual(response.status_code, 303)
                db.refresh(pending)
                self.assertEqual(pending.document_type, "Zahlungsnachweis")
                self.assertEqual(pending.document_date, date(2026, 12, 2))
                self.assertEqual(pending.summary, "Nachträglich geändert.")
                self.assertTrue(pending.ocr_confirmed)
                change = db.scalar(
                    select(PolicyChange).where(
                        PolicyChange.policy_id == policy.id,
                        PolicyChange.action == "Dokumentdetails geändert",
                    )
                )
                self.assertNotIn("Nachträglich geändert.", str(change.changes))
        engine.dispose()

    def test_failed_ocr_removes_uploaded_file(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with tempfile.TemporaryDirectory() as upload_dir, Session(engine) as db:
            user = User(email="owner@example.com", password_hash="hash", role="user", is_verified=True)
            db.add(user)
            db.flush()
            policy = Policy(
                owner_id=user.id,
                name="Home",
                provider="Test",
                premium_amount=Decimal("100"),
                premium_frequency="annual",
                cancellation_notice_days=30,
            )
            db.add(policy)
            db.commit()
            upload = UploadFile(filename="broken.pdf", file=BytesIO(b"%PDF-invalid"))

            with patch("app.UPLOAD_DIR", Path(upload_dir)), patch(
                "app.analyze_uploaded_document",
                side_effect=ValueError("Ungültiges PDF"),
            ):
                with self.assertRaises(HTTPException) as error:
                    asyncio.run(
                        add_policy_document(
                            policy.id,
                            self.make_request(f"/policies/{policy.id}/documents"),
                            csrf="csrf",
                            document=upload,
                            current_user=user,
                            db=db,
                        )
                    )
                self.assertEqual(error.exception.status_code, 400)
                self.assertEqual(list(Path(upload_dir).iterdir()), [])
                self.assertEqual(db.query(PolicyDocument).count(), 0)
        engine.dispose()

    def test_large_pdf_is_saved_for_manual_review_without_ocr(self):
        class FakePdf:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def __len__(self):
                return 21

        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with tempfile.TemporaryDirectory() as upload_dir, Session(engine, expire_on_commit=False) as db:
            user = User(email="owner@example.com", password_hash="hash", role="user", is_verified=True)
            db.add(user)
            db.flush()
            policy = Policy(
                owner_id=user.id,
                name="Home",
                provider="Test",
                premium_amount=Decimal("100"),
                premium_frequency="annual",
                cancellation_notice_days=30,
            )
            db.add(policy)
            db.commit()
            upload = UploadFile(filename="large.pdf", file=BytesIO(b"%PDF-large"))

            with patch("app.UPLOAD_DIR", Path(upload_dir)), patch(
                "app.pdfium.PdfDocument", return_value=FakePdf()
            ):
                response = asyncio.run(
                    add_policy_document(
                        policy.id,
                        self.make_request(f"/policies/{policy.id}/documents"),
                        csrf="csrf",
                        document=upload,
                        current_user=user,
                        db=db,
                    )
                )

            self.assertEqual(response.status_code, 303)
            pending = db.query(PolicyDocument).one()
            self.assertFalse(pending.ocr_confirmed)
            self.assertFalse(pending.ocr_performed)
            self.assertIsNone(pending.summary)
            self.assertEqual(pending.document_type, "Sonstiges")
            self.assertEqual(len(list(Path(upload_dir).iterdir())), 1)
            review_page = policy_detail(policy.id, self.make_request(f"/policies/{policy.id}"), current_user=user, db=db)
            self.assertIn("Manuelle Prüfung".encode(), review_page.body)
        engine.dispose()


class NewPolicyOcrTest(unittest.TestCase):
    def make_request(self, path, *, method="POST"):
        return Request(
            {
                "type": "http",
                "method": method,
                "path": path,
                "headers": [],
                "query_string": b"",
                "session": {"csrf_token": "csrf"},
            }
        )

    def test_extracts_contract_fields_from_ocr_text(self):
        fields = extract_policy_fields(
            "Versicherer: Allianz Versicherung AG\n"
            "Produktname: Komfort Hausrat\n"
            "Hausratversicherung\n"
            "Versicherungsnummer: AB-123456\n"
            "Versicherungsbeginn: 01.02.2024\n"
            "Vertragsende: 01.02.2025\n"
            "Versicherungsbeitrag monatlich: 12,50 EUR\n"
            "Kundigungsfrist: 3 Monate\n"
        )
        self.assertEqual(fields["provider"], "Allianz")
        self.assertEqual(fields["provider_domain"], "allianz.de")
        self.assertEqual(fields["name"], "Komfort Hausrat")
        self.assertEqual(fields["policy_number"], "AB-123456")
        self.assertEqual(fields["category"], "Hausratversicherung")
        self.assertEqual(fields["premium_amount"], "12.50")
        self.assertEqual(fields["premium_frequency"], "monthly")
        self.assertEqual(fields["start_date"], "2024-02-01")
        self.assertEqual(fields["end_date"], "2025-02-01")
        self.assertEqual(fields["cancellation_notice_days"], "90")
        unknown_insurer = extract_policy_fields("Versicherer: Beispiel Versicherung")
        self.assertEqual(unknown_insurer["provider"], "Beispiel Versicherung")
        self.assertNotIn("provider_domain", unknown_insurer)

    def test_new_policy_form_offers_ocr_upload(self):
        response = new_policy_page(
            self.make_request("/policies/new", method="GET"),
            current_user=User(email="owner@example.com"),
        )
        self.assertIn(b"analyze-policy-document", response.body)
        self.assertIn(b"Dokument hochladen & pr\xc3\xbcfen", response.body)
        self.assertIn(b"ocr-status-icon", response.body)

    def test_new_policy_form_allows_custom_categories(self):
        response = new_policy_page(
            self.make_request("/policies/new", method="GET"),
            current_user=User(email="owner@example.com"),
        )
        self.assertIn(b'<select name="category" data-category-select>', response.body)
        self.assertIn(b'value="__custom__"', response.body)
        self.assertIn(b'name="custom_category"', response.body)
        self.assertIn(b'maxlength="100"', response.body)
        self.assertIn(b"Risikolebensversicherung", response.body)

    def test_analysis_endpoint_returns_suggestions_and_removes_temporary_file(self):
        user = User(email="owner@example.com")
        upload = UploadFile(filename="contract.pdf", file=BytesIO(b"%PDF-test"))
        with tempfile.TemporaryDirectory() as upload_dir, patch(
            "app.UPLOAD_DIR",
            Path(upload_dir),
        ), patch(
            "app.analyze_stored_document",
            new_callable=AsyncMock,
            return_value=DocumentAnalysis(
                suggested_type="Police / Versicherungsvertrag",
                summary="Hausratversicherung für den Versicherungsnehmer.",
                policy_fields={"category": "Hausratversicherung"},
                document_date="2026-01-02",
            ),
        ):
            response = asyncio.run(
                analyze_new_policy_document(
                    self.make_request("/policies/new/analyze"),
                    csrf="csrf",
                    document=upload,
                    current_user=user,
                )
            )
            payload = json.loads(response.body)
            self.assertEqual(payload["fields"]["category"], "Hausratversicherung")
            self.assertEqual(payload["document_type"], "Police / Versicherungsvertrag")
            self.assertEqual(payload["document_date"], "2026-01-02")
            self.assertTrue(payload["has_text"])
            self.assertEqual(list(Path(upload_dir).iterdir()), [])
            self.assertEqual(response.headers["cache-control"], "no-store")

    def test_create_policy_saves_uploaded_contract_in_its_archive(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with tempfile.TemporaryDirectory() as upload_dir, Session(engine) as db:
            user = User(email="owner@example.com", password_hash="hash", role="user")
            db.add(user)
            db.commit()
            upload = UploadFile(filename="contract.pdf", file=BytesIO(b"%PDF-contract"))
            with patch("app.UPLOAD_DIR", Path(upload_dir)):
                response = asyncio.run(
                    create_policy(
                        self.make_request("/policies/new"),
                        name="Hausratversicherung",
                        provider="Beispiel Versicherung",
                        provider_domain="",
                        policy_number="AB-123456",
                        category="Hausratversicherung",
                        premium_amount=Decimal("12.50"),
                        premium_frequency="monthly",
                        start_date=date(2024, 2, 1),
                        end_date=date(2025, 2, 1),
                        cancellation_notice_days=90,
                        notes="",
                        document_type="Police / Versicherungsvertrag",
                        document_date=date(2024, 1, 15),
                        document_summary="Hausratversicherung für den Versicherungsnehmer.",
                        csrf="csrf",
                        document=upload,
                        current_user=user,
                        db=db,
                    )
                )
            self.assertEqual(response.status_code, 303)
            policy = db.query(Policy).one()
            document = db.query(PolicyDocument).one()
            self.assertEqual(policy.name, "Hausratversicherung")
            self.assertEqual(policy.policy_number, "AB-123456")
            self.assertEqual(document.policy_id, policy.id)
            self.assertEqual(document.original_name, "contract.pdf")
            self.assertTrue(document.ocr_confirmed)
            self.assertEqual(document.summary, "Hausratversicherung für den Versicherungsnehmer.")
        engine.dispose()


class PolicyOwnershipTest(unittest.TestCase):
    def test_policy_is_only_available_to_its_owner(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            owner = User(
                email="owner@example.com",
                password_hash="hash",
                role="user",
                is_verified=True,
            )
            other_user = User(
                email="other@example.com",
                password_hash="hash",
                role="user",
                is_verified=True,
            )
            db.add_all([owner, other_user])
            db.flush()
            policy = Policy(
                owner_id=owner.id,
                name="Private policy",
                provider="Test",
                premium_amount=Decimal("100.01"),
                premium_frequency="annual",
                cancellation_notice_days=90,
                notes="",
            )
            db.add(policy)
            db.commit()

            self.assertEqual(get_policy(db, policy.id, owner.id).name, "Private policy")
            with self.assertRaises(HTTPException) as error:
                get_policy(db, policy.id, other_user.id)
            self.assertEqual(error.exception.status_code, 404)

            db.add(PolicyAccess(policy_id=policy.id, user_id=other_user.id, percentage=Decimal("33.33")))
            db.commit()
            self.assertEqual(get_policy(db, policy.id, other_user.id).name, "Private policy")

            owner_cost = user_policy_cost_shares(db, [policy], owner.id)[policy.id]
            other_cost = user_policy_cost_shares(db, [policy], other_user.id)[policy.id]
            self.assertEqual(owner_cost.percentage, Decimal("66.67"))
            self.assertEqual(owner_cost.premium_amount, Decimal("66.68"))
            self.assertEqual(other_cost.percentage, Decimal("33.33"))
            self.assertEqual(other_cost.premium_amount, Decimal("33.33"))
            self.assertEqual(owner_cost.premium_amount + other_cost.premium_amount, Decimal("100.01"))
        engine.dispose()

    def test_share_percentages_are_bounded_and_have_two_decimal_places(self):
        self.assertEqual(validate_share_percentage(Decimal("0")), Decimal("0"))
        self.assertEqual(validate_share_percentage(Decimal("100.00")), Decimal("100.00"))
        for value in (Decimal("-0.01"), Decimal("100.01"), Decimal("12.345")):
            with self.subTest(value=value), self.assertRaises(HTTPException):
                validate_share_percentage(value)

    def test_owner_can_immediately_share_only_with_verified_accounts(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine, expire_on_commit=False) as db:
            owner = User(
                email="owner@example.com",
                password_hash="hash",
                role="user",
                is_verified=True,
            )
            recipient = User(
                email="recipient@example.com",
                password_hash="hash",
                role="user",
                is_verified=True,
            )
            second_recipient = User(
                email="second@example.com",
                password_hash="hash",
                role="user",
                is_verified=True,
            )
            unverified = User(
                email="unverified@example.com",
                password_hash="hash",
                role="user",
                is_verified=False,
            )
            db.add_all([owner, recipient, second_recipient, unverified])
            db.flush()
            policy = Policy(
                owner_id=owner.id,
                name="Shared policy",
                provider="Test",
                premium_amount=Decimal("100.01"),
                premium_frequency="annual",
                cancellation_notice_days=90,
                notes="",
            )
            db.add(policy)
            db.commit()
            request = Request(
                {
                    "type": "http",
                    "method": "POST",
                    "path": f"/policies/{policy.id}/shares",
                    "headers": [],
                    "query_string": b"",
                    "session": {"csrf_token": "csrf"},
                }
            )

            response = add_policy_share(
                policy.id,
                request,
                email=recipient.email,
                percentage=Decimal("33.33"),
                csrf="csrf",
                current_user=owner,
                db=db,
            )
            self.assertEqual(response.status_code, 303)
            self.assertEqual(get_policy(db, policy.id, recipient.id).name, "Shared policy")
            db.add_all(
                [
                    PolicyDocument(
                        policy_id=policy.id,
                        document_name="december.pdf",
                        original_name="december.pdf",
                        document_type="Rechnung",
                        document_date=date(2026, 12, 18),
                        uploaded_at=datetime(2026, 12, 3, tzinfo=timezone.utc),
                    ),
                    PolicyDocument(
                        policy_id=policy.id,
                        document_name="november.pdf",
                        original_name="november.pdf",
                        document_type="Police",
                        document_date=date(2025, 1, 5),
                        uploaded_at=datetime(2026, 11, 30, tzinfo=timezone.utc),
                    ),
                ]
            )
            db.commit()
            self.assertEqual(
                user_policy_cost_shares(db, [policy], recipient.id)[policy.id].premium_amount,
                Decimal("33.33"),
            )
            owner_page = policy_detail(policy.id, request, current_user=owner, db=db)
            recipient_page = policy_detail(policy.id, request, current_user=recipient, db=db)
            self.assertIn(b"Gemeinsam verwalten", owner_page.body)
            self.assertIn(b"recipient@example.com", owner_page.body)
            self.assertIn(b"Erstellt von owner@example.com", recipient_page.body)
            self.assertIn(b"Dein Kostenanteil (33.33 %)", recipient_page.body)
            self.assertLess(
                owner_page.body.index(b">2026</h3>"),
                owner_page.body.index(b">2025</h3>"),
            )
            self.assertIn(b"Stable", owner_page.body)
            self.assertIn(b"v0.2", owner_page.body)
            self.assertNotIn("Police löschen".encode(), recipient_page.body)
            update_policy_share(
                policy.id,
                recipient.id,
                request,
                percentage=Decimal("50"),
                csrf="csrf",
                current_user=owner,
                db=db,
            )
            owner_cost = user_policy_cost_shares(db, [policy], owner.id)[policy.id]
            recipient_cost = user_policy_cost_shares(db, [policy], recipient.id)[policy.id]
            self.assertEqual(owner_cost.percentage, Decimal("50.00"))
            self.assertEqual(recipient_cost.percentage, Decimal("50.00"))
            self.assertEqual(owner_cost.premium_amount + recipient_cost.premium_amount, Decimal("100.01"))

            with self.assertRaises(HTTPException) as error:
                add_policy_share(
                    policy.id,
                    request,
                    email=unverified.email,
                    percentage=Decimal("10"),
                    csrf="csrf",
                    current_user=owner,
                    db=db,
                )
            self.assertEqual(error.exception.status_code, 400)

            with self.assertRaises(HTTPException) as error:
                add_policy_share(
                    policy.id,
                    request,
                    email=second_recipient.email,
                    percentage=Decimal("60"),
                    csrf="csrf",
                    current_user=owner,
                    db=db,
                )
            self.assertEqual(error.exception.status_code, 400)

            with self.assertRaises(HTTPException) as error:
                delete_policy_share(
                    policy.id,
                    recipient.id,
                    request,
                    csrf="csrf",
                    current_user=recipient,
                    db=db,
                )
            self.assertEqual(error.exception.status_code, 404)

            with self.assertRaises(HTTPException) as error:
                delete_policy(
                    policy.id,
                    request,
                    csrf="csrf",
                    current_user=recipient,
                    db=db,
                )
            self.assertEqual(error.exception.status_code, 403)

            delete_policy_share(
                policy.id,
                recipient.id,
                request,
                csrf="csrf",
                current_user=owner,
                db=db,
            )
            with self.assertRaises(HTTPException) as error:
                get_policy(db, policy.id, recipient.id)
            self.assertEqual(error.exception.status_code, 404)
        engine.dispose()

    def test_documents_are_grouped_by_upload_month(self):
        documents = [
            PolicyDocument(
                document_name="new.pdf",
                original_name="new.pdf",
                document_type="Rechnung",
                document_date=date(2026, 12, 18),
                uploaded_at=datetime(2026, 12, 3, tzinfo=timezone.utc),
            ),
            PolicyDocument(
                document_name="also-new.pdf",
                original_name="also-new.pdf",
                document_type="Police",
                document_date=date(2026, 1, 5),
                uploaded_at=datetime(2026, 12, 1, tzinfo=timezone.utc),
            ),
            PolicyDocument(
                document_name="old.pdf",
                original_name="old.pdf",
                document_type="Police",
                document_date=date(2025, 12, 31),
                uploaded_at=datetime(2026, 11, 30, tzinfo=timezone.utc),
            ),
        ]

        groups = group_documents_by_document_date(documents)

        self.assertEqual([group.label for group in groups], ["2026", "2025"])
        self.assertEqual([month.label for month in groups[0].months], ["Dezember", "Januar"])
        self.assertEqual(
            [document.original_name for document in groups[0].months[0].documents],
            ["new.pdf"],
        )
        self.assertEqual(groups[0].months[1].documents[0].original_name, "also-new.pdf")
        self.assertEqual(groups[1].months[0].documents[0].original_name, "old.pdf")


class FamilyCostAuditTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.owner = User(
            email="owner@example.com",
            full_name="Alex Owner",
            password_hash="hash",
            role="user",
            is_verified=True,
        )
        self.member = User(
            email="member@example.com",
            full_name="Sam Member",
            password_hash="hash",
            role="user",
            is_verified=True,
        )
        self.outsider = User(
            email="outsider@example.com",
            password_hash="hash",
            role="user",
            is_verified=True,
        )
        self.db.add_all([self.owner, self.member, self.outsider])
        self.db.flush()
        self.shared_policy = Policy(
            owner_id=self.owner.id,
            name="Shared home policy",
            provider="Example Insurance",
            category="Hausratversicherung",
            premium_amount=Decimal("120.00"),
            premium_frequency="annual",
            cancellation_notice_days=90,
            notes="old private note",
        )
        self.private_policy = Policy(
            owner_id=self.owner.id,
            name="Private policy",
            provider="Hidden Insurance",
            premium_amount=Decimal("600.00"),
            premium_frequency="annual",
            cancellation_notice_days=90,
            notes="",
        )
        self.db.add_all([self.shared_policy, self.private_policy])
        self.db.flush()
        self.db.add(
            PolicyAccess(
                policy_id=self.shared_policy.id,
                user_id=self.member.id,
                percentage=Decimal("25.00"),
            )
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def make_request(self, path, user, method="GET"):
        return Request(
            {
                "type": "http",
                "http_version": "1.1",
                "method": method,
                "scheme": "http",
                "path": path,
                "raw_path": path.encode(),
                "query_string": b"",
                "headers": [],
                "client": ("testclient", 50000),
                "server": ("testserver", 80),
                "session": {
                    "csrf_token": "csrf",
                    "user_id": user.id,
                    "user_name": user.full_name or user.email,
                },
            }
        )

    def test_duplicate_warning_is_shown_in_policy_list_and_detail(self):
        self.shared_policy.policy_number = "ABC-123"
        duplicate = Policy(
            owner_id=self.owner.id,
            name="Doppelte Police",
            provider=self.shared_policy.provider,
            category=self.shared_policy.category,
            policy_number="abc123",
            premium_amount=Decimal("120.00"),
            premium_frequency="annual",
            cancellation_notice_days=90,
        )
        self.db.add(duplicate)
        self.db.commit()

        request = self.make_request("/policies", self.owner)
        page = policies_page(request, current_user=self.owner, db=self.db)
        self.assertIn("Mögliche Duplikate und ähnliche Versicherungen".encode(), page.body)
        self.assertIn(b"Doppelte Police", page.body)
        self.assertIn("Gleiche Versicherungsart".encode(), page.body)
        self.assertIn(b'class="duplicate-policy"', page.body)

        detail = policy_detail(self.shared_policy.id, request, current_user=self.owner, db=self.db)
        self.assertIn("Mögliche Duplikate und ähnliche Versicherungen".encode(), detail.body)
        self.assertIn(b"Doppelte Police", detail.body)
        self.assertIn("Gleiche Versicherungsart".encode(), detail.body)

    def test_family_and_cost_views_only_include_accessible_policies(self):
        request = self.make_request("/family", self.member)
        family_page = family_overview(request, current_user=self.member, db=self.db)
        costs_page = cost_overview(
            self.make_request("/costs", self.member),
            current_user=self.member,
            db=self.db,
        )

        self.assertIn(b"Shared home policy", family_page.body)
        self.assertIn(b'class="nav-logout"', family_page.body)
        self.assertIn(b"nav-logout-button", family_page.body)
        self.assertLess(
            family_page.body.index(b'class="nav-logout"'),
            family_page.body.index(b'<nav class="main-nav" aria-label="Hauptnavigation">'),
        )
        self.assertNotIn(b"Private policy", family_page.body)
        self.assertNotIn(b"Hidden Insurance", family_page.body)
        self.assertIn(b"Alex Owner", family_page.body)
        self.assertIn(b"Sam Member", family_page.body)
        self.assertIn(b"30,00", costs_page.body)
        self.assertNotIn(b"600,00", costs_page.body)
        self.assertNotIn(b"Private policy", costs_page.body)

        participants_by_policy, person_totals = policy_participant_costs(
            self.db,
            [self.shared_policy],
        )
        self.assertEqual(
            {
                participant.user_id: participant.annual_amount
                for participant in participants_by_policy[self.shared_policy.id]
            },
            {
                self.owner.id: Decimal("90.00"),
                self.member.id: Decimal("30.00"),
            },
        )
        self.assertEqual(
            {person.user_id: person.annual_amount for person in person_totals},
            {
                self.owner.id: Decimal("90.00"),
                self.member.id: Decimal("30.00"),
            },
        )

    def test_history_is_limited_to_accessible_policies(self):
        self.db.add_all(
            [
                PolicyChange(
                    policy_id=self.shared_policy.id,
                    policy_name=self.shared_policy.name,
                    owner_id=self.owner.id,
                    actor_id=self.owner.id,
                    actor_name="Alex Owner",
                    action="Police angelegt",
                    changes={"Bezeichnung": {"alt": "–", "neu": "Shared home policy"}},
                ),
                PolicyChange(
                    policy_id=self.private_policy.id,
                    policy_name=self.private_policy.name,
                    owner_id=self.owner.id,
                    actor_id=self.owner.id,
                    actor_name="Alex Owner",
                    action="Private change",
                ),
            ]
        )
        self.db.commit()

        history_page = change_history(
            self.make_request("/history", self.member),
            current_user=self.member,
            db=self.db,
        )
        policy_history_page = policy_change_history(
            self.shared_policy.id,
            self.make_request(f"/policies/{self.shared_policy.id}/history", self.member),
            current_user=self.member,
            db=self.db,
        )

        self.assertIn(b"Police angelegt", history_page.body)
        self.assertNotIn(b"Private policy", history_page.body)
        self.assertNotIn(b"Private change", history_page.body)
        self.assertIn(b"Police angelegt", policy_history_page.body)
        with self.assertRaises(HTTPException) as error:
            policy_change_history(
                self.shared_policy.id,
                self.make_request(
                    f"/policies/{self.shared_policy.id}/history",
                    self.outsider,
                ),
                current_user=self.outsider,
                db=self.db,
            )
        self.assertEqual(error.exception.status_code, 404)

    def test_new_premium_invoice_updates_current_premium_only(self):
        self.shared_policy.start_date = date(2026, 1, 1)
        self.db.commit()
        pending = PolicyDocument(
            policy_id=self.shared_policy.id,
            document_name="new-invoice.pdf",
            original_name="new-invoice.pdf",
            document_type="Beitragsrechnung",
            document_date=date(2026, 12, 1),
            summary="Neue Rechnung",
            ocr_confirmed=False,
        )
        self.db.add(pending)
        self.db.commit()

        response = confirm_ocr_document(
            self.shared_policy.id,
            pending.id,
            self.make_request(f"/policies/{self.shared_policy.id}/documents/{pending.id}/confirm", self.owner, "POST"),
            document_type="Neue Beitragsrechnung",
            document_date=date(2026, 12, 1),
            summary="Angepasst",
            new_premium_amount=Decimal("150.00"),
            new_premium_frequency="monthly",
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )

        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.shared_policy.premium_amount, Decimal("150.00"))
        self.assertEqual(self.shared_policy.premium_frequency, "monthly")
        self.assertEqual(self.shared_policy.start_date, date(2026, 1, 1))
        self.assertEqual(pending.document_type, "Neue Beitragsrechnung")
        change = self.db.scalar(
            select(PolicyChange).where(
                PolicyChange.policy_id == self.shared_policy.id,
                PolicyChange.action == "Dokument abgelegt",
            )
        )
        self.assertEqual(change.changes["Beitrag"]["neu"], "150.00")

    def test_policy_changes_are_logged_without_note_contents_and_survive_deletion(self):
        request = self.make_request(f"/policies/{self.shared_policy.id}/edit", self.owner, "POST")
        asyncio.run(
            update_policy(
                self.shared_policy.id,
                request,
                name="Updated home policy",
                provider="Example Insurance",
                provider_domain="",
                policy_number="",
                category="Hausratversicherung",
                premium_amount=Decimal("120.00"),
                premium_frequency="annual",
                start_date=None,
                end_date=None,
                cancellation_notice_days=90,
                notes="new private note",
                csrf="csrf",
                current_user=self.owner,
                db=self.db,
            )
        )
        change = self.db.scalar(
            select(PolicyChange).where(
                PolicyChange.policy_id == self.shared_policy.id,
                PolicyChange.action == "Policendaten geändert",
            )
        )
        self.assertIsNotNone(change)
        self.assertEqual(change.changes["Bezeichnung"]["neu"], "Updated home policy")
        self.assertNotIn("old private note", str(change.changes))
        self.assertNotIn("new private note", str(change.changes))

        delete_policy(
            self.shared_policy.id,
            self.make_request(f"/policies/{self.shared_policy.id}/delete", self.owner, "POST"),
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        deletion = self.db.scalar(
            select(PolicyChange).where(
                PolicyChange.policy_id == self.shared_policy.id,
                PolicyChange.action == "Police gelöscht",
            )
        )
        self.assertIsNotNone(deletion)
        history_page = change_history(
            self.make_request("/history", self.owner),
            current_user=self.owner,
            db=self.db,
        )
        self.assertIn(b"Police gel\xc3\xb6scht", history_page.body)

    def test_share_mutations_are_recorded(self):
        request = self.make_request("/shares", self.owner, "POST")
        add_policy_share(
            self.private_policy.id,
            request,
            email=self.member.email,
            percentage=Decimal("25"),
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        update_policy_share(
            self.private_policy.id,
            self.member.id,
            request,
            percentage=Decimal("40"),
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        delete_policy_share(
            self.private_policy.id,
            self.member.id,
            request,
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )

        changes = list(
            self.db.scalars(
                select(PolicyChange)
                .where(PolicyChange.policy_id == self.private_policy.id)
                .order_by(PolicyChange.id)
            )
        )
        self.assertEqual(
            [change.action for change in changes],
            ["Freigabe erteilt", "Kostenanteil geändert", "Freigabe entfernt"],
        )
        self.assertEqual(changes[0].changes["Kostenanteil"]["neu"], "25%")
        self.assertEqual(changes[1].changes["Kostenanteil"], {"alt": "25.00%", "neu": "40%"})
        self.assertEqual(changes[2].changes["Kostenanteil"]["alt"], "40.00%")

    def test_document_actions_are_logged_without_ocr_summary(self):
        document = PolicyDocument(
            policy_id=self.shared_policy.id,
            document_name="not-present-audit-test.pdf",
            original_name="invoice.pdf",
            document_type="Sonstiges",
            document_date=date(2026, 5, 1),
            summary="sensitive OCR text",
            ocr_confirmed=False,
        )
        self.db.add(document)
        self.db.commit()
        request = self.make_request(
            f"/policies/{self.shared_policy.id}/documents/{document.id}/confirm",
            self.member,
            "POST",
        )
        confirm_ocr_document(
            self.shared_policy.id,
            document.id,
            request,
            document_type="Beitragsrechnung",
            document_date=date(2026, 5, 2),
            summary="another sensitive OCR text",
            csrf="csrf",
            current_user=self.member,
            db=self.db,
        )
        confirmation = self.db.scalar(
            select(PolicyChange).where(PolicyChange.action == "Dokument abgelegt")
        )
        self.assertIsNotNone(confirmation)
        self.assertNotIn("sensitive OCR text", str(confirmation.changes))
        self.assertNotIn("another sensitive OCR text", str(confirmation.changes))

        with patch("app.remove_document"):
            delete_policy_document(
                self.shared_policy.id,
                document.id,
                self.make_request(
                    f"/policies/{self.shared_policy.id}/documents/{document.id}/delete",
                    self.member,
                    "POST",
                ),
                csrf="csrf",
                current_user=self.member,
                db=self.db,
            )
        deletion = self.db.scalar(
            select(PolicyChange).where(PolicyChange.action == "Dokument gelöscht")
        )
        self.assertIsNotNone(deletion)
        self.assertEqual(deletion.changes["Dokument"]["alt"], "invoice.pdf")

    def test_person_cost_rounding_preserves_the_policy_total(self):
        policy = Policy(
            owner_id=self.owner.id,
            name="Rounding policy",
            provider="Example Insurance",
            premium_amount=Decimal("0.01"),
            premium_frequency="annual",
            cancellation_notice_days=90,
            notes="",
        )
        self.db.add(policy)
        self.db.flush()
        self.db.add(
            PolicyAccess(
                policy_id=policy.id,
                user_id=self.member.id,
                percentage=Decimal("50.00"),
            )
        )
        self.db.commit()

        participants_by_policy, _ = policy_participant_costs(self.db, [policy])
        amounts = [
            participant.annual_amount
            for participant in participants_by_policy[policy.id]
        ]
        self.assertEqual(sum(amounts, Decimal("0")), Decimal("0.01"))


class NoEmailAdminAuthTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.admin = User(
            email=None,
            username="admin",
            full_name="Administrator",
            password_hash=hash_password("0000"),
            role="admin",
            is_verified=True,
            must_change_password=True,
        )
        self.owner = User(
            email="owner@example.com",
            full_name="Policy Owner",
            password_hash=hash_password("owner-password"),
            role="user",
            is_verified=True,
            tutorial_version=TUTORIAL_VERSION,
        )
        self.db.add_all([self.admin, self.owner])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def make_request(self, path, *, method="POST"):
        return Request(
            {
                "type": "http",
                "http_version": "1.1",
                "method": method,
                "scheme": "http",
                "path": path,
                "raw_path": path.encode(),
                "query_string": b"",
                "headers": [],
                "client": ("testclient", 50000),
                "server": ("testserver", 80),
                "session": {
                    "csrf_token": "csrf",
                    "user_id": self.admin.id,
                    "user_role": self.admin.role,
                    "user_name": self.admin.full_name,
                    "auth_version": self.admin.auth_version,
                },
            }
        )

    def test_username_login_requires_first_login_password_change(self):
        self.assertEqual(validate_username(" Admin "), "admin")
        with self.assertRaises(HTTPException):
            validate_username("a")
        self.assertEqual(find_user_for_login(self.db, "admin").id, self.admin.id)

        request = self.make_request("/login")
        response = login(
            request,
            identifier="admin",
            password="0000",
            csrf="csrf",
            db=self.db,
        )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/settings?password_required=1")
        self.assertTrue(request.session["must_change_password"])

        response = change_password(
            self.make_request("/settings/password"),
            current_password="0000",
            new_password="new-admin-password",
            password_confirm="new-admin-password",
            csrf="csrf",
            current_user=self.admin,
            db=self.db,
        )
        self.assertEqual(response.headers["location"], "/settings?password_changed=1")
        self.assertFalse(self.admin.must_change_password)
        self.assertTrue(verify_password("new-admin-password", self.admin.password_hash))
        self.assertFalse(verify_password("0000", self.admin.password_hash))

    def test_email_login_remains_supported(self):
        response = login(
            self.make_request("/login"),
            identifier="owner@example.com",
            password="owner-password",
            csrf="csrf",
            db=self.db,
        )
        self.assertEqual(response.headers["location"], "/")

    def test_first_login_shows_tutorial_and_completion_marks_it_seen(self):
        self.owner.tutorial_version = 0
        self.db.commit()
        response = login(
            self.make_request("/login"),
            identifier=self.owner.email,
            password="owner-password",
            csrf="csrf",
            db=self.db,
        )
        self.assertEqual(response.headers["location"], "/tutorial")

        request = self.make_request("/tutorial")
        request.session.update(
            {
                "user_id": self.owner.id,
                "user_role": self.owner.role,
                "user_name": self.owner.full_name,
                "auth_version": self.owner.auth_version,
            }
        )
        page = tutorial_page(request, current_user=self.owner, db=self.db)
        self.assertIn("So funktioniert Policenakte".encode(), page.body)
        self.assertIn(b"Policen anlegen", page.body)

        response = complete_tutorial(request, csrf="csrf", current_user=self.owner, db=self.db)
        self.assertEqual(self.owner.tutorial_version, TUTORIAL_VERSION)
        self.assertEqual(response.headers["location"], "/")

        response = login(
            self.make_request("/login"),
            identifier=self.owner.email,
            password="owner-password",
            csrf="csrf",
            db=self.db,
        )
        self.assertEqual(response.headers["location"], "/")

    def test_new_tutorial_version_shows_only_new_steps(self):
        self.owner.tutorial_version = TUTORIAL_VERSION
        self.db.commit()
        new_step = {
            "version": TUTORIAL_VERSION + 1,
            "title": "Neue Duplikatprüfung",
            "text": "Diese Funktion ist neu.",
        }
        with patch("app.TUTORIAL_VERSION", TUTORIAL_VERSION + 1), patch(
            "app.TUTORIAL_STEPS", (*TUTORIAL_STEPS, new_step)
        ):
            response = login(
                self.make_request("/login"),
                identifier=self.owner.email,
                password="owner-password",
                csrf="csrf",
                db=self.db,
            )
            self.assertEqual(response.headers["location"], "/tutorial")
            request = self.make_request("/tutorial")
            request.session.update(
                {
                    "user_id": self.owner.id,
                    "user_role": self.owner.role,
                    "user_name": self.owner.full_name,
                    "auth_version": self.owner.auth_version,
                }
            )
            page = tutorial_page(request, current_user=self.owner, db=self.db)
            self.assertIn(b"Neue Duplikatpr\xc3\xbcfung", page.body)
            self.assertNotIn(b"Policen anlegen", page.body)

            response = complete_tutorial(request, csrf="csrf", current_user=self.owner, db=self.db)
            self.assertEqual(self.owner.tutorial_version, TUTORIAL_VERSION + 1)

    def test_temporary_password_session_is_limited_to_settings_and_logout(self):
        request = self.make_request("/policies")
        request.session["must_change_password"] = True

        async def next_response(_request):
            return Response("ok")

        response = asyncio.run(add_security_headers(request, next_response))
        self.assertEqual(response.status_code, 303)
        self.assertEqual(response.headers["location"], "/settings?password_required=1")

    def test_admin_is_blocked_from_insurance_routes(self):
        with self.assertRaises(HTTPException) as error:
            get_current_user(self.make_request("/policies"), db=self.db)
        self.assertEqual(error.exception.status_code, 403)
        self.assertEqual(
            get_current_user(self.make_request("/admin"), db=self.db).id,
            self.admin.id,
        )

    def test_auth_version_change_invalidates_existing_sessions(self):
        request = self.make_request("/admin")
        self.admin.auth_version += 1
        self.db.commit()
        with self.assertRaises(HTTPException) as error:
            get_current_user(request, db=self.db)
        self.assertEqual(error.exception.status_code, 303)
        self.assertEqual(error.exception.headers["Location"], "/login")
        self.assertNotIn("user_id", request.session)

    def test_admin_can_create_role_manage_deactivate_and_reset_local_accounts(self):
        dashboard_page = admin_dashboard(
            self.make_request("/admin", method="GET"),
            current_user=self.admin,
            db=self.db,
        )
        self.assertIn(b"Administration", dashboard_page.body)
        self.assertIn(b"Policen im System", dashboard_page.body)

        request = self.make_request("/admin/users")
        response = create_local_user(
            request,
            username="newuser",
            full_name="New Local User",
            temporary_password="initial-pass",
            role="user",
            csrf="csrf",
            current_user=self.admin,
            db=self.db,
        )
        self.assertEqual(response.status_code, 303)
        user = self.db.scalar(select(User).where(User.username == "newuser"))
        self.assertIsNotNone(user)
        self.assertIsNone(user.email)
        self.assertTrue(user.must_change_password)
        users_page = admin_users_page(
            self.make_request("/admin/users", method="GET"),
            current_user=self.admin,
            db=self.db,
        )
        self.assertIn(b"New Local User", users_page.body)
        self.assertIn(b"Passwort setzen", users_page.body)

        update_user_role(
            user.id,
            request,
            role="admin",
            csrf="csrf",
            current_user=self.admin,
            db=self.db,
        )
        self.assertEqual(user.role, "admin")
        self.assertEqual(user.auth_version, 2)

        toggle_user_active(
            user.id,
            request,
            csrf="csrf",
            current_user=self.admin,
            db=self.db,
        )
        self.assertFalse(user.is_active)
        self.assertEqual(user.auth_version, 3)

        reset_user_password(
            user.id,
            request,
            temporary_password="another-pass",
            csrf="csrf",
            current_user=self.admin,
            db=self.db,
        )
        self.assertTrue(user.must_change_password)
        self.assertEqual(user.auth_version, 4)
        self.assertTrue(verify_password("another-pass", user.password_hash))
        actions = list(
            self.db.scalars(
                select(AdminAuditLog).order_by(AdminAuditLog.id)
            )
        )
        self.assertEqual(len(actions), 4)
        self.assertEqual(actions[-1].action, "Temporäres Passwort gesetzt")
        self.assertNotIn("another-pass", str(actions[-1].details))
        dashboard_after_actions = admin_dashboard(
            self.make_request("/admin", method="GET"),
            current_user=self.admin,
            db=self.db,
        )
        self.assertIn(b"Tempor\xc3\xa4res Passwort gesetzt", dashboard_after_actions.body)

    def test_email_share_can_find_verified_user_by_username(self):
        policy = Policy(
            owner_id=self.owner.id,
            name="Admin shared policy",
            provider="Example",
            premium_amount=Decimal("10.00"),
            premium_frequency="annual",
            cancellation_notice_days=90,
            notes="",
        )
        self.db.add(policy)
        self.db.commit()
        response = add_policy_share(
            policy.id,
            self.make_request(f"/policies/{policy.id}/shares"),
            email="admin",
            percentage=Decimal("20"),
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(get_policy(self.db, policy.id, self.admin.id).name, "Admin shared policy")


class PolicyExportTest(unittest.TestCase):
    def call_with_invalid_range(self, response):
        messages = []

        async def receive():
            return {"type": "http.disconnect"}

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/policies/1/export",
            "raw_path": b"/policies/1/export",
            "query_string": b"",
            "root_path": "",
            "headers": [(b"host", b"testserver"), (b"range", b"invalid")],
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
        }
        asyncio.run(response(scope, receive, send))
        return messages

    def test_export_filename_collision_ignores_case(self):
        first = PolicyDocument(
            id=1,
            policy_id=1,
            document_name="first.pdf",
            original_name="Invoice.pdf",
            document_type="Sonstiges",
            document_date=date(2026, 1, 1),
        )
        second = PolicyDocument(
            id=2,
            policy_id=1,
            document_name="second.pdf",
            original_name="invoice.pdf",
            document_type="Sonstiges",
            document_date=date(2026, 1, 1),
        )
        used_name_keys = set()
        first_name = unique_export_filename(first, used_name_keys)
        used_name_keys.add(first_name.casefold())
        second_name = unique_export_filename(second, used_name_keys)

        self.assertNotEqual(first_name.casefold(), second_name.casefold())
        self.assertTrue(second_name.endswith(f"_{second.id}.pdf"))

    def test_export_contains_named_documents_and_policy_data(self):
        engine = create_engine("sqlite://")
        Base.metadata.create_all(engine)
        with tempfile.TemporaryDirectory() as upload_dir, Session(engine, expire_on_commit=False) as db:
            user = User(
                email="owner@example.com",
                password_hash="hash",
                role="user",
                is_verified=True,
            )
            db.add(user)
            db.flush()
            policy = Policy(
                owner_id=user.id,
                name="Hausrat / 2026",
                provider="Test",
                premium_amount=Decimal("120.50"),
                premium_frequency="annual",
                cancellation_notice_days=30,
                notes="Export test",
            )
            db.add(policy)
            db.flush()
            stored_path = Path(upload_dir) / "stored.pdf"
            stored_path.write_bytes(b"%PDF-export")
            document = PolicyDocument(
                policy_id=policy.id,
                document_name=stored_path.name,
                original_name="Rechnung final.pdf",
                document_type="Beitragsrechnung",
                document_date=date(2026, 12, 18),
                summary="Beitragsfälligkeit",
                ocr_confirmed=True,
            )
            change = PolicyChange(
                policy_id=policy.id,
                policy_name=policy.name,
                owner_id=user.id,
                actor_name="Owner",
                action="Testaktion",
                changes={"Notiz": {"alt": "–", "neu": "Export test"}},
            )
            db.add(document)
            db.add(change)
            db.commit()

            with patch("app.UPLOAD_DIR", Path(upload_dir)):
                response = export_policy(policy.id, current_user=user, db=db)
                try:
                    self.assertEqual(response.media_type, "application/zip")
                    self.assertEqual(response.headers["cache-control"], "no-store")
                    expected_name = "documents/2026-12-18_Beitragsrechnung_Rechnung_final.pdf"
                    with zipfile.ZipFile(response.path) as archive:
                        self.assertIn("policy.json", archive.namelist())
                        self.assertIn(expected_name, archive.namelist())
                        self.assertEqual(archive.read(expected_name), b"%PDF-export")
                        payload = json.loads(archive.read("policy.json"))
                        self.assertEqual(payload["policy"]["name"], "Hausrat / 2026")
                        self.assertEqual(payload["documents"][0]["file"], expected_name)
                        self.assertEqual(payload["history"][0]["action"], "Testaktion")
                finally:
                    if Path(response.path).exists():
                        messages = self.call_with_invalid_range(response)
                        self.assertEqual(messages[0]["status"], 400)
                    self.assertFalse(Path(response.path).exists())
        engine.dispose()


class ReadOnlySharingTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.owner = User(email="owner@example.com", password_hash="hash", role="user", is_verified=True)
        self.reader = User(email="reader@example.com", password_hash="hash", role="user", is_verified=True)
        self.editor = User(email="editor@example.com", password_hash="hash", role="user", is_verified=True)
        self.db.add_all([self.owner, self.reader, self.editor])
        self.db.flush()
        self.policy = Policy(
            owner_id=self.owner.id,
            name="Shared policy",
            provider="Test",
            premium_amount=Decimal("100"),
            premium_frequency="annual",
            cancellation_notice_days=30,
        )
        self.db.add(self.policy)
        self.db.flush()
        self.db.add_all(
            [
                PolicyAccess(
                    policy_id=self.policy.id,
                    user_id=self.reader.id,
                    percentage=Decimal("25"),
                    read_only=True,
                ),
                PolicyAccess(
                    policy_id=self.policy.id,
                    user_id=self.editor.id,
                    percentage=Decimal("25"),
                    read_only=False,
                ),
            ]
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def make_request(self, path):
        return Request(
            {
                "type": "http",
                "method": "POST",
                "path": path,
                "headers": [],
                "query_string": b"",
                "session": {"csrf_token": "csrf"},
            }
        )

    def test_read_only_can_view_but_cannot_write(self):
        self.assertEqual(get_policy(self.db, self.policy.id, self.reader.id).id, self.policy.id)
        with self.assertRaises(HTTPException) as error:
            get_policy(self.db, self.policy.id, self.reader.id, write=True)
        self.assertEqual(error.exception.status_code, 403)
        self.assertEqual(
            get_policy(self.db, self.policy.id, self.editor.id, write=True).id,
            self.policy.id,
        )

        page = policy_detail(
            self.policy.id,
            self.make_request(f"/policies/{self.policy.id}"),
            current_user=self.reader,
            db=self.db,
        )
        self.assertIn(b"Leserechte", page.body)
        self.assertNotIn(b"document-upload", page.body)
        self.assertNotIn(b">Bearbeiten</a>", page.body)

    def test_read_only_upload_is_rejected_before_file_processing(self):
        request = self.make_request(f"/policies/{self.policy.id}/documents")
        upload = UploadFile(filename="test.pdf", file=BytesIO(b"%PDF-test"))
        with patch("app.store_document", new=AsyncMock()) as store:
            with self.assertRaises(HTTPException) as error:
                asyncio.run(
                    add_policy_document(
                        self.policy.id,
                        request,
                        csrf="csrf",
                        document=upload,
                        current_user=self.reader,
                        db=self.db,
                    )
                )
            self.assertEqual(error.exception.status_code, 403)
            store.assert_not_awaited()

    def test_owner_can_change_read_only_flag(self):
        update_policy_share(
            self.policy.id,
            self.reader.id,
            self.make_request(f"/policies/{self.policy.id}/shares/{self.reader.id}"),
            percentage=Decimal("25"),
            read_only=False,
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        self.assertEqual(get_policy(self.db, self.policy.id, self.reader.id, write=True).id, self.policy.id)

    def test_omitted_read_only_preserves_existing_permission(self):
        update_policy_share(
            self.policy.id,
            self.reader.id,
            self.make_request(f"/policies/{self.policy.id}/shares/{self.reader.id}"),
            percentage=Decimal("25"),
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        access = self.db.scalar(
            select(PolicyAccess).where(
                PolicyAccess.policy_id == self.policy.id,
                PolicyAccess.user_id == self.reader.id,
            )
        )
        self.assertTrue(access.read_only)
        with self.assertRaises(HTTPException) as error:
            get_policy(self.db, self.policy.id, self.reader.id, write=True)
        self.assertEqual(error.exception.status_code, 403)


class PaymentReminderTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.owner = User(
            email="owner@example.com",
            password_hash="hash",
            role="user",
            is_verified=True,
        )
        self.db.add(self.owner)
        self.db.flush()
        self.policy = Policy(
            owner_id=self.owner.id,
            name="Kfz",
            provider="Test",
            premium_amount=Decimal("100"),
            premium_frequency="monthly",
            start_date=date(2026, 12, 20),
            cancellation_notice_days=30,
            reminders_enabled=False,
        )
        self.db.add(self.policy)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def make_request(self):
        return Request(
            {
                "type": "http",
                "method": "POST",
                "path": f"/policies/{self.policy.id}/reminders",
                "headers": [],
                "query_string": b"",
                "session": {"csrf_token": "csrf"},
            }
        )

    def test_opt_in_and_duplicate_prevention(self):
        self.assertFalse(self.policy.reminders_enabled)
        update_policy_reminders(
            self.policy.id,
            self.make_request(),
            enabled=True,
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        self.assertTrue(self.policy.reminders_enabled)
        with patch("app.send_email", return_value=True) as send:
            self.assertEqual(
                send_due_payment_reminders(self.db, today=date(2026, 12, 18)),
                1,
            )
            self.assertEqual(
                send_due_payment_reminders(self.db, today=date(2026, 12, 18)),
                0,
            )
            send.assert_called_once()
        self.assertEqual(self.policy.last_reminder_payment_date, date(2026, 12, 20))

    def test_reenable_does_not_resend_processed_payment(self):
        self.policy.reminders_enabled = True
        self.policy.last_reminder_payment_date = date(2026, 12, 20)
        self.db.commit()
        update_policy_reminders(
            self.policy.id,
            self.make_request(),
            enabled=False,
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        update_policy_reminders(
            self.policy.id,
            self.make_request(),
            enabled=True,
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        with patch("app.send_email", return_value=True) as send:
            self.assertEqual(
                send_due_payment_reminders(self.db, today=date(2026, 12, 18)),
                0,
            )
            send.assert_not_called()

    def test_payment_history_prevents_resend_after_schedule_change(self):
        self.policy.reminders_enabled = True
        self.db.commit()
        with patch("app.send_email", return_value=True) as send:
            self.assertEqual(
                send_due_payment_reminders(self.db, today=date(2026, 12, 18)),
                1,
            )
            self.policy.start_date = date(2026, 12, 19)
            self.db.commit()
            self.assertEqual(
                send_due_payment_reminders(self.db, today=date(2026, 12, 18)),
                1,
            )
            self.policy.start_date = date(2026, 12, 20)
            self.db.commit()
            self.assertEqual(
                send_due_payment_reminders(self.db, today=date(2026, 12, 18)),
                0,
            )
            self.assertEqual(send.call_count, 2)
        reminders = list(self.db.scalars(select(PaymentReminder)))
        self.assertEqual(len(reminders), 2)

    def test_disabled_policy_sends_nothing(self):
        with patch("app.send_email", return_value=True) as send:
            self.assertEqual(
                send_due_payment_reminders(self.db, today=date(2026, 12, 18)),
                0,
            )
            send.assert_not_called()

    def test_failed_delivery_is_retried(self):
        self.policy.reminders_enabled = True
        self.db.commit()
        with patch("app.send_email", side_effect=[False, True]) as send:
            self.assertEqual(
                send_due_payment_reminders(self.db, today=date(2026, 12, 18)),
                0,
            )
            self.assertIsNone(self.policy.last_reminder_payment_date)
            self.assertEqual(
                send_due_payment_reminders(self.db, today=date(2026, 12, 18)),
                1,
            )
            self.assertEqual(send.call_count, 2)


class ContractReviewTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://")
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine, expire_on_commit=False)
        self.owner = User(
            email="owner@example.com",
            full_name="Policy Owner",
            password_hash=hash_password("owner-password"),
            role="user",
            is_verified=True,
            tutorial_version=TUTORIAL_VERSION,
        )
        self.db.add(self.owner)
        self.db.flush()
        self.due_policy = self.make_policy("Fällige Police", date.today() - timedelta(days=1))
        self.future_policy = self.make_policy("Zukünftige Police", date.today() + timedelta(days=30))
        self.db.add_all([self.due_policy, self.future_policy])
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def make_policy(self, name, end_date):
        return Policy(
            owner_id=self.owner.id,
            name=name,
            provider="Test",
            premium_amount=Decimal("100"),
            premium_frequency="annual",
            end_date=end_date,
            cancellation_notice_days=30,
        )

    def make_request(self, path, *, method="GET"):
        return Request(
            {
                "type": "http",
                "http_version": "1.1",
                "method": method,
                "scheme": "http",
                "path": path,
                "raw_path": path.encode(),
                "query_string": b"",
                "headers": [],
                "client": ("testclient", 50000),
                "server": ("testserver", 80),
                "session": {
                    "csrf_token": "csrf",
                    "user_id": self.owner.id,
                    "user_role": self.owner.role,
                    "user_name": self.owner.full_name,
                    "auth_version": self.owner.auth_version,
                },
            }
        )

    def test_login_offers_due_contract_and_continue_marks_it_reviewed(self):
        response = login(
            self.make_request("/login", method="POST"),
            identifier=self.owner.email,
            password="owner-password",
            csrf="csrf",
            db=self.db,
        )
        self.assertEqual(response.headers["location"], "/contract-review")

        page = contract_review_page(
            self.make_request("/contract-review"),
            current_user=self.owner,
            db=self.db,
        )
        self.assertIn(b"F\xc3\xa4llige Police", page.body)
        self.assertNotIn(b"Zuk\xc3\xbcnftige Police", page.body)

        old_end_date = self.due_policy.end_date
        response = review_contract(
            self.due_policy.id,
            self.make_request(f"/contract-review/{self.due_policy.id}", method="POST"),
            decision="continue",
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        self.assertEqual(response.headers["location"], "/")
        self.assertEqual(self.due_policy.end_date, old_end_date)
        self.assertEqual(self.due_policy.contract_reviewed_end_date, old_end_date)
        self.assertEqual(due_contract_policies(self.db, self.owner.id), [])

        response = login(
            self.make_request("/login", method="POST"),
            identifier=self.owner.email,
            password="owner-password",
            csrf="csrf",
            db=self.db,
        )
        self.assertEqual(response.headers["location"], "/")

    def test_extend_contract_moves_end_date_by_one_year(self):
        old_end_date = self.due_policy.end_date
        response = review_contract(
            self.due_policy.id,
            self.make_request(f"/contract-review/{self.due_policy.id}", method="POST"),
            decision="extend",
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        self.assertEqual(response.headers["location"], "/")
        self.assertEqual(self.due_policy.end_date, add_months(old_end_date, 12))
        self.assertEqual(self.due_policy.contract_reviewed_end_date, old_end_date)
        change = self.db.scalar(
            select(PolicyChange).where(
                PolicyChange.policy_id == self.due_policy.id,
                PolicyChange.action == "Vertrag um ein Jahr verlängert",
            )
        )
        self.assertEqual(change.changes["Vertragsende"]["neu"], self.due_policy.end_date.strftime("%d.%m.%Y"))

    def test_still_expired_extension_waits_until_next_login(self):
        self.due_policy.end_date = date.today() - timedelta(days=800)
        self.db.commit()
        old_end_date = self.due_policy.end_date
        response = review_contract(
            self.due_policy.id,
            self.make_request(f"/contract-review/{self.due_policy.id}", method="POST"),
            decision="extend",
            csrf="csrf",
            current_user=self.owner,
            db=self.db,
        )
        self.assertEqual(response.headers["location"], "/")
        self.assertLess(self.due_policy.end_date, date.today())
        self.assertEqual(self.due_policy.contract_reviewed_end_date, old_end_date)
        self.assertEqual(
            [policy.id for policy in due_contract_policies(self.db, self.owner.id)],
            [self.due_policy.id],
        )


if __name__ == "__main__":
    unittest.main()
