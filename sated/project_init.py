"""Create the starter project using only the files bundled with the CLI."""
from contextlib import ExitStack
import errno
from importlib.resources import files
from pathlib import Path


STARTER_PATHS = ("README.md", "src/main.sated", "tests/main.satedtest")


def remove_empty(directory):
    try:
        directory.rmdir()
    except OSError as error:
        if error.errno not in (errno.ENOENT, errno.ENOTEMPTY, errno.EEXIST):
            raise


def init_project(target):
    templates = files("sated").joinpath("starter")
    # Load all resources before touching the destination, including when running from a zipapp.
    contents = {name: templates.joinpath(Path(name).name).read_bytes() for name in STARTER_PATHS}
    with ExitStack() as rollback:
        try:
            target.mkdir()
        except FileExistsError:
            if target.is_symlink() or not target.is_dir():
                raise ValueError(f"{target}: choose a new or empty project directory") from None
            if any(target.iterdir()):
                raise ValueError(f"{target}: directory is not empty; choose a new or empty directory") from None
        else:
            rollback.callback(remove_empty, target)

        # Claim README first. Two initializers cannot both acquire it.
        for name, data in contents.items():
            path = target / name
            if path.parent != target:
                path.parent.mkdir()
                rollback.callback(remove_empty, path.parent)
            with path.open("xb") as output:
                rollback.callback(path.unlink, missing_ok=True)
                output.write(data)
        rollback.pop_all()
