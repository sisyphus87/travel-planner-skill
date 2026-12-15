"""Check paths a reader can actually follow, independently of the wording of each rule."""
from pathlib import Path
import re
import sys
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from ota import PROVIDERS


def links(path):
    """Local inline links in the Skill's Markdown, excluding fenced examples."""
    source = re.sub(r"^```.*?^```[ \t]*$", "", path.read_text(encoding="utf-8"), flags=re.S | re.M)
    for raw in re.findall(r"\]\(([^)\s]+)\)", source):
        parsed = urlsplit(raw)
        if parsed.scheme or parsed.netloc:
            continue
        target = (path.parent / unquote(parsed.path)).resolve() if parsed.path else path
        yield target, unquote(parsed.fragment)


def anchors(path):
    source = path.read_text(encoding="utf-8")
    ids = set(re.findall(r'<a id="([^"]+)"', source))
    for title in re.findall(r"^#{1,6} +(.+)$", source, re.M):
        ids.add(re.sub(r"[^\w -]", "", title.lower()).replace(" ", "-"))
    return ids


class SkillRoutes(unittest.TestCase):
    def test_readme_ota_channels_match_default_providers(self):
        names = {"同程": "tongcheng", "飞猪": "fliggy", "携程": "ctrip", "美团": "meituan"}
        rows = {}
        for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines():
            if not line.startswith("|"):
                continue
            match = re.search(r"`search (\w+)`", line)
            if match:
                kind = match.group(1)
                self.assertNotIn(kind, rows)
                rows[kind] = tuple(names[n] for n in re.findall("|".join(names), line.split("|")[2]))
        self.assertEqual(rows, PROVIDERS)

    def test_reference_modules_reachable_from_skill(self):
        # A link only in the human README must not mask a module missing from the Skill.
        pending = [ROOT / "SKILL.md"]
        seen = set()
        while pending:
            page = pending.pop()
            if page in seen:
                continue
            seen.add(page)
            for target, _ in links(page):
                if target.suffix == ".md" and target.is_relative_to(ROOT) and target.is_file():
                    pending.append(target)
        missing = set((ROOT / "references").rglob("*.md")) - seen
        self.assertFalse(missing, sorted(str(p.relative_to(ROOT)) for p in missing))

    def test_local_links_and_sections_resolve(self):
        for page in [ROOT / "SKILL.md", ROOT / "planning-guide.md", ROOT / "README.md",
                     ROOT / "examples/README.md", *(ROOT / "references").rglob("*.md")]:
            for target, section in links(page):
                with self.subTest(page=str(page.relative_to(ROOT)), target=str(target), section=section):
                    self.assertTrue(target.is_relative_to(ROOT) and target.is_file())
                    if section and target.suffix == ".md":
                        self.assertIn(section, anchors(target))
