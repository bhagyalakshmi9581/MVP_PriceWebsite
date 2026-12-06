import subprocess
import sys
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
CONFIGURE_SITE_SCRIPT = REPOSITORY_ROOT / "scripts" / "configure_site.py"


def test_configure_site_replaces_only_the_api_meta_placeholder(tmp_path):
    source = tmp_path / "index.html"
    output = tmp_path / "_site" / "index.html"
    source.write_text(
        '<meta name="api-base-url" content="__API_BASE_URL__">\n'
        'const apiBaseUrl = apiSetting === "__API_BASE_URL__" ? "" : apiSetting;\n',
        encoding="utf-8",
    )

    subprocess.run(
        [
            sys.executable,
            str(CONFIGURE_SITE_SCRIPT),
            "--input",
            str(source),
            "--output",
            str(output),
            "--api-base-url",
            "https://api.example.run.app/",
        ],
        check=True,
        cwd=REPOSITORY_ROOT,
    )

    configured_html = output.read_text(encoding="utf-8")
    assert '<meta name="api-base-url" content="https://api.example.run.app">' in configured_html
    assert 'apiSetting === "__API_BASE_URL__"' in configured_html
