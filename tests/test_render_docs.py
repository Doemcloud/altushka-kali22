import re
import sys
import xml.dom.minidom
from pathlib import Path

from PIL import Image

from conftest import REPO

sys.path.insert(0, str(REPO / "tools"))
import render_docs  # noqa: E402

DOCS = [REPO / "README.md", *sorted((REPO / "docs").glob("*.md"))]


def test_terminal_svg_is_valid_and_escapes_text():
    svg, width, height = render_docs.terminal_svg("title", ["$ echo <a&b>", "# комментарий", "вывод"])
    xml.dom.minidom.parseString(svg)
    assert "&lt;a&amp;b&gt;" in svg and 'fill="#9a86ad"># комментарий' in svg
    assert height == render_docs.TITLE_BAR + 3 * render_docs.LINE_HEIGHT + 2 * render_docs.PADDING
    plain = render_docs.terminal_svg("title", ["# Заголовок"], comments=False)[0]
    assert 'fill="#ecdff5"># Заголовок' in plain
    wider = render_docs.terminal_svg("title", ["x" * 100])[1]
    assert wider > width


def test_demo_scenes_use_real_cli_output(tmp_path):
    scenes = render_docs.demo_scenes(tmp_path / "sandbox")
    assert set(scenes) == {"example-engage", "example-scope", "example-journal", "example-report", "example-vpn",
                           "example-doctor", "example-trace", "example-seal", "example-window"}
    assert "След 9: убрано" in scenes["example-trace"] and "Следов: 2, не убрано: 1" in scenes["example-trace"]
    assert any("остались следы" in line for line in scenes["example-trace"])
    assert scenes["example-seal"][-1].endswith("существовали не позже 2026-11-17 04:15:02 UTC")
    assert "Окно работ: 22:00-06:00 пн,вт,ср,чт,пт, закрыто до 17.11 22:00" in scenes["example-window"]
    assert "Серверы VPN: 198.51.100.7" in scenes["example-vpn"]
    assert any("сервер VPN тоже разрешён (198.51.100.7)" in line for line in scenes["example-vpn"])
    doctor = scenes["example-doctor"]
    assert doctor[0] == "$ altushka doctor"
    assert "[OK] Файрвол ufw: включён" in doctor and "[OK] Параметры ядра: применены" in doctor
    assert any(line.startswith("[!!] Слушающие порты: слушают 4444/tcp") for line in doctor)
    assert any("~/.zsh_history:2 (пароль в аргументе -p)" in line for line in doctor)
    assert not any("Winter2026" in line for line in doctor)
    assert any(line.startswith("[!!] Проекты заказчиков: открыты: acme") for line in doctor)
    assert scenes["example-report"][0] == "$ altushka report"
    assert "# Отчёт по проекту «acme» — черновик" in scenes["example-report"]
    version = (REPO / "config/variant-altushka/includes.chroot/etc/altushka-release").read_text().strip()
    assert f"- **Система:** Altushka-kali {version}" in scenes["example-report"]
    assert "[открыт] acme" in scenes["example-engage"]
    assert "10.10.21.15: ВНЕ границ работ" in scenes["example-scope"]
    assert "Целей: 2. Контроль границ включён." in scenes["example-scope"]
    journal = scenes["example-journal"]
    assert any("цепочка цела" in line for line in journal)
    assert journal[-1] == "запись 7: изменена, удалена или переставлена"
    assert not any(str(tmp_path) in line for lines in scenes.values() for line in lines)


def test_fake_capture():
    assert render_docs.fake_capture(["lsblk", "-rno", "TYPE"]) == (0, "disk\npart\ncrypt\n")
    assert render_docs.fake_capture(["systemctl", "is-active", "ssh"]) == (3, "")


def test_svg_size_keeps_proportions():
    assert render_docs.svg_size(REPO / "docs/images/src/workspace.svg") == (1200, 600)


def test_build_and_main_render_every_image(tmp_path, capsys):
    source = tmp_path / "docs/images/src"
    source.mkdir(parents=True)
    (source / "one.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 100"><rect width="400" height="100"/></svg>')
    assert render_docs.main(["render_docs.py", str(tmp_path)]) == 0
    printed = capsys.readouterr().out.splitlines()
    assert printed == ["docs/images/one.png", "docs/images/example-engage.png", "docs/images/example-scope.png",
                       "docs/images/example-journal.png", "docs/images/example-trace.png",
                       "docs/images/example-seal.png", "docs/images/example-window.png", "docs/images/example-report.png",
                       "docs/images/example-vpn.png", "docs/images/example-doctor.png"]
    with Image.open(tmp_path / "docs/images/one.png") as img:
        assert img.size == (1200, 300)


def test_committed_images_match_sources():
    for source in (REPO / "docs/images/src").glob("*.svg"):
        with Image.open(REPO / "docs/images" / (source.stem + ".png")) as img:
            assert img.size == render_docs.svg_size(source)


def test_docs_reference_only_existing_files():
    assert len(DOCS) >= 6
    for doc in DOCS:
        for target in re.findall(r"\]\((?!https?://|#)([^)#]+)", doc.read_text(encoding="utf-8")):
            assert (doc.parent / target).exists(), f"{doc.name}: {target}"


def test_every_doc_image_is_used():
    text = "".join(doc.read_text(encoding="utf-8") for doc in DOCS)
    for image in (REPO / "docs/images").iterdir():
        if image.is_file():
            assert f"images/{image.name}" in text, image.name
