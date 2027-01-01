import asyncio
import json
import unittest

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from starlette.requests import Request
from starlette.responses import Response

from app import Base, User, add_security_headers, set_language, templates
from translations import translate_html, translation_context


def make_request(path="/", *, session=None, method="GET"):
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": method,
            "scheme": "http",
            "path": path,
            "raw_path": path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [(b"accept", b"text/html")],
            "client": ("test", 123),
            "server": ("test", 80),
            "session": session or {"csrf_token": "csrf"},
        }
    )


class TranslationTest(unittest.TestCase):
    def test_html_translation_preserves_internal_values_and_dynamic_content(self):
        template = templates.env.from_string(
            '<p>Policen {{ name }} und {{ summary }}</p>'
            '<input value="{{ name }}" title="Police: {{ name }}">'
        )
        with translation_context(True):
            rendered = template.render(
                name="Police und Müller",
                summary="Vertrag und Dokumentation",
            )

        translated = translate_html(rendered)

        self.assertIn("Policies Police und Müller and Vertrag und Dokumentation", translated)
        self.assertIn('value="Police und Müller"', translated)
        self.assertIn('title="Policy: Police und Müller"', translated)
        self.assertNotIn("\ue000", translated)
        self.assertNotIn("\ue001", translated)

    def test_known_dynamic_labels_translate_but_option_values_stay_unchanged(self):
        template = templates.env.from_string(
            '<select><option value="{{ document_type }}">{{ document_type }}</option></select>'
        )
        with translation_context(True):
            rendered = template.render(document_type="Neue Beitragsrechnung")

        translated = translate_html(rendered)

        self.assertIn('value="Neue Beitragsrechnung"', translated)
        self.assertIn(">New premium invoice</option>", translated)

    def test_english_login_page_contains_switcher_and_translated_labels(self):
        request = make_request("/login", session={"language": "en", "csrf_token": "csrf"})
        rendered = templates.get_template("login.html").render(
            request=request,
            csrf_token="csrf",
            app_version="0.3",
            app_release_status="Stable",
        )

        translated = translate_html(rendered)

        self.assertIn('lang="en"', translated)
        self.assertIn("data-language-select", translated)
        self.assertIn("Welcome back", translated)
        self.assertIn("Email address or username", translated)
        self.assertIn('name="email"', translated)
        self.assertIn("Policenakte", translated)

    def test_middleware_translates_html_and_json_but_not_internal_values(self):
        async def run_checks():
            html_request = make_request(
                "/policies",
                session={"language": "en", "user_id": 1, "csrf_token": "csrf"},
            )

            async def html_next(_request):
                return Response(
                    '<h1>Policen</h1><input value="Neue Beitragsrechnung">',
                    media_type="text/html",
                )

            html_response = await add_security_headers(html_request, html_next)
            self.assertIn("Policies", html_response.body.decode())
            self.assertIn('value="Neue Beitragsrechnung"', html_response.body.decode())

            json_request = make_request(
                "/policies/1",
                session={"language": "en", "user_id": 1, "csrf_token": "csrf"},
            )

            async def json_next(_request):
                return Response(
                    json.dumps(
                        {
                            "detail": "Police nicht gefunden.",
                            "document_type": "Neue Beitragsrechnung",
                        }
                    ),
                    media_type="application/json",
                )

            json_response = await add_security_headers(json_request, json_next)
            payload = json.loads(json_response.body)
            self.assertEqual(payload["detail"], "Policy not found.")
            self.assertEqual(payload["document_type"], "Neue Beitragsrechnung")

        asyncio.run(run_checks())

    def test_language_route_persists_user_preference_and_validates_redirect(self):
        engine = create_engine("sqlite:///:memory:")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            user = User(
                email="language@example.com",
                password_hash="hash",
                role="user",
                is_verified=True,
                is_active=True,
            )
            db.add(user)
            db.commit()
            request = make_request("/policies", session={"csrf_token": "csrf"}, method="POST")

            response = set_language(
                request,
                csrf="csrf",
                language="en",
                next_path="/policies",
                current_user=user,
                db=db,
            )

            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.headers["location"], "/policies")
            self.assertEqual(request.session["language"], "en")
            db.refresh(user)
            self.assertEqual(user.language, "en")

            unsafe_response = set_language(
                request,
                csrf="csrf",
                language="de",
                next_path="https://example.com/elsewhere",
                current_user=user,
                db=db,
            )
            self.assertEqual(unsafe_response.headers["location"], "/")
            self.assertEqual(request.session["language"], "de")


if __name__ == "__main__":
    unittest.main()
