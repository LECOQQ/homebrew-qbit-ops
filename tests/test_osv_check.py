"""Tests of scripts/osv_check.py: no network, OSV answers are simulated."""

from __future__ import annotations

import http.client
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import osv_check  # noqa: E402
from osv_check import CheckError, Resource  # noqa: E402

FORMULA = """\
class Demo < Formula
  url "https://files.pythonhosted.org/packages/aa/bb/demo-1.0.tar.gz"

  resource "certifi" do
    url "https://files.pythonhosted.org/packages/51/33/certifi-2026.11.20.tar.gz"
    sha256 "00"
  end

  resource "Pygments" do
    url "https://files.pythonhosted.org/packages/49/2e/pygments-2.21.0.tar.gz"
    sha256 "11"
  end

  resource "linkify-it-py" do
    url "https://files.pythonhosted.org/packages/2e/c9/linkify_it_py-2.1.0.tar.gz"
    sha256 "22"
  end

  resource "wheel-only" do
    url "https://files.pythonhosted.org/packages/ab/cd/wheel_only-3.4-py3-none-any.whl"
    sha256 "33"
  end
end
"""


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def answer(*results: dict) -> dict:
    return {"results": list(results)}


class ParseResources(unittest.TestCase):
    def test_reads_name_and_version_of_every_resource_not_the_package_url(self):
        self.assertEqual(
            osv_check.parse_resources(FORMULA),
            [
                Resource("certifi", "2026.11.20"),
                Resource("pygments", "2.21.0"),
                Resource("linkify-it-py", "2.1.0"),
                Resource("wheel-only", "3.4"),
            ],
        )

    def test_a_formula_without_resource_parses_to_nothing(self):
        self.assertEqual(osv_check.parse_resources('url "https://x/demo-1.tar.gz"\n'), [])

    def test_a_resource_without_url_is_an_error(self):
        with self.assertRaises(CheckError):
            osv_check.parse_resources('resource "a" do\n  sha256 "00"\nend\n')

    def test_a_resource_swallowing_the_next_block_is_an_error(self):
        text = 'resource "a" do\nend\nresource "b" do\n  url "https://x/b-1.tar.gz"\nend\n'
        with self.assertRaises(CheckError):
            osv_check.parse_resources(text)

    def test_a_comment_after_do_does_not_hide_the_resource(self):
        text = 'resource "a" do # keep\n  url "https://x/a-1.0.tar.gz"\nend\n'
        self.assertEqual(osv_check.parse_resources(text), [Resource("a", "1.0")])

    def test_a_resource_line_that_is_not_parsed_is_an_error(self):
        text = "resource 'a' do\n  url \"https://x/a-1.0.tar.gz\"\nend\n"
        with self.assertRaises(CheckError):
            osv_check.parse_resources(text)

    def test_an_url_without_a_version_is_an_error(self):
        with self.assertRaises(CheckError):
            osv_check.parse_resources('resource "a" do\n  url "https://x/a.tar.gz"\nend\n')


class Advisories(unittest.TestCase):
    RESOURCES = [Resource("certifi", "1"), Resource("idna", "2")]

    def test_lists_only_the_resources_with_vulns_in_query_order(self):
        found = osv_check.advisories(
            self.RESOURCES,
            answer({"vulns": [{"id": "GHSA-b"}, {"id": "GHSA-a"}]}, {}),
        )
        self.assertEqual(found, [(self.RESOURCES[0], ["GHSA-a", "GHSA-b"])])

    def test_no_vulns_anywhere_is_clean(self):
        self.assertEqual(osv_check.advisories(self.RESOURCES, answer({}, {})), [])

    def test_a_short_answer_is_an_error_not_a_pass(self):
        with self.assertRaises(CheckError):
            osv_check.advisories(self.RESOURCES, answer({}))

    def test_a_malformed_answer_is_an_error(self):
        for bad in ({}, {"results": "x"}, [], answer("x", {})):
            with self.subTest(bad=bad), self.assertRaises(CheckError):
                osv_check.advisories(self.RESOURCES, bad)

    def test_a_next_page_token_is_an_error(self):
        with self.assertRaises(CheckError):
            osv_check.advisories(self.RESOURCES, answer({}, {"next_page_token": "t"}))

    def test_a_vuln_without_id_is_an_error_not_a_crash(self):
        with self.assertRaises(CheckError):
            osv_check.advisories(self.RESOURCES, answer({"vulns": [{}]}, {}))

    def test_report_names_package_version_and_advisory(self):
        text = osv_check.report([(self.RESOURCES[0], ["GHSA-a"])])
        self.assertIn("certifi 1", text)
        self.assertIn("GHSA-a", text)


class QueryOsv(unittest.TestCase):
    RESOURCES = [Resource("certifi", "1")]

    def test_posts_one_pypi_query_per_resource(self):
        seen = {}

        def urlopen(request, timeout):
            seen["body"] = json.loads(request.data)
            return FakeResponse(b'{"results": [{}]}')

        self.assertEqual(osv_check.query_osv(self.RESOURCES, urlopen), {"results": [{}]})
        self.assertEqual(
            seen["body"],
            {"queries": [{"package": {"name": "certifi", "ecosystem": "PyPI"}, "version": "1"}]},
        )

    def test_a_network_failure_is_an_error_after_the_retries(self):
        calls = []

        def urlopen(request, timeout):
            calls.append(1)
            raise urllib.error.URLError("unreachable")

        with mock.patch.object(osv_check.time, "sleep"):
            with self.assertRaises(CheckError):
                osv_check.query_osv(self.RESOURCES, urlopen)
        self.assertEqual(len(calls), osv_check.ATTEMPTS)

    def assert_retried_then_error(self, failure):
        calls = []

        def urlopen(request, timeout):
            calls.append(1)
            raise failure(request)

        with mock.patch.object(osv_check.time, "sleep"):
            with self.assertRaises(CheckError):
                osv_check.query_osv(self.RESOURCES, urlopen)
        self.assertEqual(len(calls), osv_check.ATTEMPTS)

    def test_a_cut_connection_is_retried_then_an_error(self):
        for name, failure in {
            "reset": lambda request: ConnectionResetError("reset by peer"),
            "disconnected": lambda request: http.client.RemoteDisconnected("closed"),
            "incomplete": lambda request: http.client.IncompleteRead(b"{"),
        }.items():
            with self.subTest(name):
                self.assert_retried_then_error(failure)

    def test_a_5xx_and_a_429_are_retried(self):
        for code in (503, 429):
            with self.subTest(code):
                self.assert_retried_then_error(
                    lambda request: urllib.error.HTTPError(request.full_url, code, "x", {}, None)
                )

    def test_a_client_error_is_not_retried(self):
        calls = []

        def urlopen(request, timeout):
            calls.append(1)
            raise urllib.error.HTTPError(request.full_url, 400, "bad", {}, None)

        with self.assertRaises(CheckError):
            osv_check.query_osv(self.RESOURCES, urlopen)
        self.assertEqual(len(calls), 1)

    def test_an_unreadable_answer_is_an_error(self):
        with mock.patch.object(osv_check.time, "sleep"):
            with self.assertRaises(CheckError):
                osv_check.query_osv(
                    self.RESOURCES, lambda request, timeout: FakeResponse(b"<html>")
                )


class Main(unittest.TestCase):
    def run_main(self, text: str, query) -> tuple[int, str, str]:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "demo.rb"
            path.write_text(text, encoding="utf-8")
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = osv_check.main([str(path)], query)
        return code, out.getvalue(), err.getvalue()

    def test_exit_0_without_advisory(self):
        code, out, _ = self.run_main(FORMULA, lambda resources: answer(*[{}] * len(resources)))
        self.assertEqual(code, 0)
        self.assertIn("OK", out)

    def test_exit_1_lists_package_version_and_advisory(self):
        def query(resources):
            return answer({"vulns": [{"id": "GHSA-xxxx"}]}, *[{}] * (len(resources) - 1))

        code, out, _ = self.run_main(FORMULA, query)
        self.assertEqual(code, 1)
        self.assertIn("certifi 2026.11.20", out)
        self.assertIn("GHSA-xxxx", out)

    def test_exit_2_on_a_network_error(self):
        def query(resources):
            raise CheckError("OSV unreachable")

        code, out, err = self.run_main(FORMULA, query)
        self.assertEqual(code, 2)
        self.assertEqual(out, "")
        self.assertIn("OSV unreachable", err)

    def test_exit_2_on_a_formula_that_does_not_parse(self):
        code, _, err = self.run_main('resource "a" do\nend\n', lambda r: answer())
        self.assertEqual(code, 2)
        self.assertIn("ERROR", err)

    def test_exit_2_when_nothing_was_checked(self):
        code, out, _ = self.run_main("class Demo < Formula\nend\n", lambda r: answer())
        self.assertEqual(code, 2)
        self.assertEqual(out, "")

    def test_exit_2_on_a_missing_file(self):
        err = io.StringIO()
        with redirect_stderr(err):
            code = osv_check.main(["/nonexistent/demo.rb"], lambda r: answer())
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err.getvalue())


if __name__ == "__main__":
    unittest.main()
