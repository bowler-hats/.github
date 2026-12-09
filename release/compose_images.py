"""Images of a deploy compose, read as YAML (deliver.sh): every service names an image pinned by digest, and the file
pulls in nothing else (no `include`, no `extends` of another file, no `build`). Prints nothing and exits 0 when it holds;
else names what is wrong on stderr and exits 1. Needs PyYAML (the guard's virtual environment).
Usage: python3 compose_images.py docker-compose.yml"""
import re
import sys

import yaml

PINNED = re.compile(r"^[^\s@]+@sha256:[0-9a-f]{64}$")


def problems(doc):
    if not isinstance(doc, dict) or not isinstance(doc.get("services"), dict) or not doc["services"]:
        return ["no services"]
    out = []
    for key in doc:
        if key not in ("name", "services", "networks", "volumes", "configs", "secrets") and not str(key).startswith("x-"):
            out.append("top-level key %r" % key)
    for name, svc in doc["services"].items():
        if not isinstance(svc, dict):
            out.append("service %s is not a mapping" % name)
            continue
        image = svc.get("image")
        if not isinstance(image, str) or not PINNED.match(image.strip()):
            out.append("service %s: image %r not pinned by digest" % (name, image))
        if "build" in svc:
            out.append("service %s builds an image" % name)
        if isinstance(svc.get("extends"), dict) and "file" in svc["extends"]:
            out.append("service %s extends another file" % name)
    return out


def main(path):
    with open(path, encoding="utf-8") as f:
        try:
            doc = yaml.safe_load(f)
        except yaml.YAMLError as e:
            print("not valid YAML: %s" % e, file=sys.stderr)
            return 1
    found = problems(doc)
    for p in found:
        print(p, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
