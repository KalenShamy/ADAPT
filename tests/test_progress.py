import io
import unittest

import paths  # noqa: F401

from converter.progress import StreamProgress, format_elapsed, no_progress, report_step
from test_generate_review import ANSWER, paragraph, protocol_with_duration
from converter.generate.fill import section_label
from converter.generate.review import review_copied_sections
from helpers import FakeClient


class FakeClock:
    def __init__(self, *readings):
        self.readings = iter(readings)

    def __call__(self):
        return next(self.readings)


class ProgressTests(unittest.TestCase):
    def test_format_elapsed(self):
        self.assertEqual(format_elapsed(5), "0m05s")
        self.assertEqual(format_elapsed(125), "2m05s")
        self.assertEqual(format_elapsed(3725), "1h02m05s")

    def test_stream_progress_appends_elapsed_time(self):
        stream = io.StringIO()
        progress = StreamProgress(stream, FakeClock(100.0, 165.0))
        report_step(progress, "review", 12, 87, "4.2.4 Rationale for Trial Duration")
        self.assertEqual(stream.getvalue(), "[review] 12/87 4.2.4 Rationale for Trial Duration [1m05s]\n")

    def test_no_progress_does_nothing(self):
        self.assertIsNone(no_progress("ignored"))

    def test_review_reports_each_section_through_the_callback(self):
        protocol, _ = protocol_with_duration([paragraph("Duration is 12 weeks.")])
        messages = []
        review_copied_sections(protocol, FakeClient(ANSWER), progress=messages.append)
        self.assertEqual(len(messages), 1)
        self.assertRegex(messages[0], r"^\[review\] 1/1 4\.2\.4 ")

    def test_section_label_names_an_unnumbered_section_once(self):
        self.assertEqual(section_label({"number": "4.2.4", "title": "Rationale"}), "4.2.4 Rationale")
        self.assertEqual(section_label({"number": "", "title": "Definition of AE"}), "Definition of AE")
        self.assertEqual(section_label({"number": None, "title": "Definition of AE"}), "Definition of AE")


if __name__ == "__main__":
    unittest.main()
