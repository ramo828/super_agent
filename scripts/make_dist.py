"""Create a clean source distribution using git archive and git metadata."""
import subprocess
from pathlib import Path


def main() -> None:
    root = Path.cwd()
    dist = root / "dist"
    dist.mkdir(exist_ok=True)
    archive = dist / "super-agent-source.tar"
    subprocess.run(["git", "archive", "--format=tar", "--prefix=super-agent/", "-o", str(archive), "HEAD"], check=True)
    print(archive)


if __name__ == "__main__":
    main()
