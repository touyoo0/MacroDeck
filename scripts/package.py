"""Crée deck-macros-<version>.zip, installable dans Decky."""
import json
import zipfile

version = json.load(open("package.json"))["version"]
name = f"deck-macros-{version}.zip"
with zipfile.ZipFile(name, "w", zipfile.ZIP_DEFLATED) as z:
    for f in ["plugin.json", "package.json", "main.py", "dist/index.js"]:
        z.write(f, "deck-macros/" + f)
print(name)
