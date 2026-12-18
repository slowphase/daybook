"""Local supervisor checks. No browser server or network is started."""
import json
import runpy
import subprocess
import tempfile
from pathlib import Path

import pytest

harness=runpy.run_path("tests/live_case.py")
diagnostics=harness["diagnostics"]


def test_failed_case_retains_only_safe_fields(tmp_path):
    sensitive="private-placeholder"
    error={"message":"expect("+sensitive,"stack":f"{sensitive}/shell.spec.ts:123:9","snippet":sensitive}
    report={"stats":{"unexpected":1,"expected":sensitive,"notes":sensitive},
            "suites":[{"specs":[{"line":88,"tests":[{"results":[
                {"status":"failed","error":error,"attachments":[sensitive]}]}]}]}]}
    with pytest.raises(SystemExit):
        with tempfile.TemporaryDirectory(dir=tmp_path) as tmp, diagnostics(Path(tmp),"webkit",sensitive) as rec:
            rec["phase"]="playwright"
            (Path(tmp)/"results.json").write_text(json.dumps(report))
            (Path(tmp)/"state").write_text(sensitive)
            raise SystemExit(sensitive)
    assert not Path(tmp).exists()
    path,=tmp_path.iterdir()
    assert path.stat().st_mode & 0o777==0o600
    assert sensitive not in path.read_text()
    result=json.loads(path.read_bytes())
    assert len(result.pop("case_sha256"))==64
    assert result==dict(engine="webkit",phase="playwright",status="failed",failure="SystemExit",
                        category="assertion",counts={"unexpected":1},test_line=88,assertion_line=123)


def test_missing_and_truncated_reports_preserve_original_failure(tmp_path):
    for partial in [None,'{"secret":']:
        with pytest.raises(subprocess.TimeoutExpired):
            with tempfile.TemporaryDirectory(dir=tmp_path) as tmp, diagnostics(Path(tmp),"firefox","case"):
                if partial:(Path(tmp)/"results.json").write_text(partial)
                raise subprocess.TimeoutExpired("sensitive command",100)
    assert len(list(tmp_path.iterdir()))==2
    for path in tmp_path.iterdir():
        assert "sensitive" not in path.read_text()
        assert json.loads(path.read_bytes())["report"]=="missing-or-invalid"


def test_success_leaves_no_diagnostic(tmp_path):
    with tempfile.TemporaryDirectory(dir=tmp_path) as tmp, diagnostics(Path(tmp),"chromium","case"):
        pass
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("cookies,expected",[
    ([b"control=visible"],200),([],403),([b"__Host-sentinel=protected"],403),
    ([b"control=visible; secure-visible=protected"],403),
    ([b"control=visible",b"__Host-sentinel=protected"],403),
])
def test_webkit_witness_inspects_every_cookie_header(cookies,expected):
    import asyncio
    app=runpy.run_path("tests/cookie_witness.py")["app"]
    messages=[]
    async def send(message):messages.append(message)
    scope=dict(method="GET",raw_path=b"http://cookie-check.invalid/",query_string=b"",
               headers=[(b"host",b"cookie-check.invalid")]+[(b"cookie",v) for v in cookies])
    asyncio.run(app(scope,None,send))
    assert messages[0]["status"]==expected
    assert messages[1]["body"]==(b"control only" if expected==200 else b"blocked")
