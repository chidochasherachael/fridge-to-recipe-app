"""The home-screen icon files, and the setting that serves them at /app/static/."""
import tomllib

import pytest
from PIL import Image

from fridge_to_recipe.config import REPO_ROOT


@pytest.mark.parametrize(("name", "size"), [("icon-180.png", 180), ("icon-512.png", 512)])
def test_icon_files_are_square_pngs_of_the_right_size(name, size):
    with Image.open(REPO_ROOT / "static" / name) as im:
        assert im.format == "PNG"
        assert im.size == (size, size)
        assert im.mode == "RGB"  # no transparency: iOS shows see-through corners as black


def test_streamlit_serves_the_static_folder():
    settings = tomllib.loads((REPO_ROOT / ".streamlit" / "config.toml").read_text())
    assert settings["server"]["enableStaticServing"] is True
