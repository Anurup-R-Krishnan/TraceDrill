from __future__ import annotations

import json
from xml.etree import ElementTree as ET

import pytest

from tracedrill.application.certification_service import CertificationService
from tracedrill.domain.certification_reporting import (
    certification_junit_xml,
    certification_sarif,
    write_certification_bundle,
)
from tracedrill.domain.models import CertificationRequest


@pytest.mark.asyncio
async def test_certification_reports_and_bundle_are_machine_readable(tmp_path):
    report = await CertificationService().execute(CertificationRequest())
    assert report.status == "passed"

    junit = ET.fromstring(certification_junit_xml(report))
    assert junit.attrib["failures"] == "0"
    assert junit.attrib["tests"] == "13"

    sarif = certification_sarif(report)
    assert sarif["version"] == "2.1.0"
    assert sarif["runs"][0]["results"] == []
    json.dumps(sarif)

    manifest = write_certification_bundle(report, tmp_path)
    assert manifest["status"] == "passed"
    assert (tmp_path / "index.html").exists()
    assert (tmp_path / "certification.json").exists()
    assert (tmp_path / "junit.xml").exists()
    assert (tmp_path / "results.sarif").exists()
    assert len(list((tmp_path / "cases").glob("*.json"))) == 6
