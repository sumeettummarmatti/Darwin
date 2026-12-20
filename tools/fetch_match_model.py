"""Fetch the chat's sentence model once and check its fingerprints: ``python -m tools.fetch_match_model``."""
import urllib.request

from core.router.local_match import FILES, SOURCE, model_dir, verified


def main() -> int:
    folder = model_dir()
    if verified(folder):
        print(f"already there: {folder}")
        return 0
    folder.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        part = folder / f"{name}.part"
        urllib.request.urlretrieve(f"{SOURCE}/{name}", part)
        part.replace(folder / name)
    if not verified(folder):
        for name in FILES:
            (folder / name).unlink(missing_ok=True)
        print("the files did not match their fingerprints, so they were removed")
        return 1
    print(f"ready: {folder}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
