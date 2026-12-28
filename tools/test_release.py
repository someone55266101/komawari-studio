"""Run the distribution tests in an isolated directory, without a tracked ZIP."""
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with TemporaryDirectory(prefix="komawari-") as directory:
        work = Path(directory)
        source = work / "komawari-studio"
        source.mkdir()
        with ZipFile(work / "komawari-studio-v1.4-release.zip", "w", ZIP_DEFLATED) as archive:
            for name in ("komawari-studio.html", "操作説明.txt"):
                shutil.copyfile(ROOT / source.name / name, source / name)
                archive.write(source / name, name)
        for test in ("v13_smoke.py", "v13_regression.py", "v14_characters.py"):
            subprocess.run([sys.executable, ROOT / "tests" / test], cwd=work, check=True)


if __name__ == "__main__":
    main()
