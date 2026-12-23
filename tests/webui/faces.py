#!/usr/bin/env python3
"""The digits' moving pictures in the page are the firmware's own frames: python3 tests/webui/faces.py [--write]"""
import pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAGE = ROOT / "www/hatch-config.js"


def firmware():
    art, yaml = (ROOT / "components/hatch_rest/display_art.h").read_text(), (ROOT / "unhatched.yaml").read_text()
    lists = {}
    for name, body in re.findall(r"static const Frame (\w+)\[\] = \{(.*?)\n\};", art, re.S):
        found = re.findall(r"\{\{0x(\w\w), 0x(\w\w), 0x(\w\w), 0x(\w\w)\}, ([01]), +(\d+)\}", body)
        assert len(found) == body.count("{{"), name
        lists[name] = ";".join(f"{a}{b}{c}{d}{':' if colon == '1' else ''}/{ms}" for a, b, c, d, colon, ms in found)
    faces = {name: lists[var] for name, var in re.findall(r'\{"([\w-]+)", (\w+), sizeof', art)}
    font = re.search(r"TXT_FONT\[96\] = \{(.*?)\};", yaml, re.S).group(1)
    return faces, "".join(re.findall(r"0x(\w\w)", font))


def lines():
    faces, letters = firmware()
    assert len(letters) == 192
    return "".join(f"  '{n}': '{f}',\n" for n, f in faces.items()), f"const LETTERS = '{letters}';\n"


if __name__ == "__main__":
    page, (faces, letters) = PAGE.read_text(), lines()
    new = re.sub(r"(const ART = \{\n).*?(  Bunny:)", lambda m: m[1] + faces + m[2], page, flags=re.S)
    new = re.sub(r"const LETTERS = '.*?';\n", lambda m: letters, new)
    assert "const ART = {" in new and "const LETTERS" in new
    if "--write" in sys.argv:
        PAGE.write_text(new)
    elif new != page:
        sys.exit("The page's faces differ from the firmware's: python3 tests/webui/faces.py --write")
    print(f"{len(firmware()[0])} faces, the same in the page and the firmware")
