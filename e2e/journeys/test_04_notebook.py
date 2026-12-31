# SPDX-License-Identifier: Apache-2.0
"""In JupyterLab: an example's own notebook run from top to bottom, then a run stepped."""

import json
import shutil
from pathlib import Path

from e2e.looking import Watched
from e2e.stack import BIN, EXAMPLES, answering, free_port, program, settings

TOKEN = "journey"  # noqa: S105  # of a server that lasts as long as the journey


async def test_an_example_s_notebook_and_a_run_stepped(watched: Watched, tmp_path: Path) -> None:
    page = watched.page
    folder = tmp_path / "reflection"
    _ = shutil.copytree(EXAMPLES / "reflection", folder)
    notebook = folder / "reflection.ipynb"
    document = json.loads(notebook.read_text("utf-8"))
    stepped = "waldiez.start('reflection.waldiez', 'hi', step=True)"
    document["cells"].append(
        {
            "cell_type": "code",
            "id": "stepped",
            "execution_count": None,
            "metadata": {},
            "outputs": [],
            "source": f"held = {stepped}",
        }
    )
    _ = notebook.write_text(json.dumps(document), "utf-8")
    port = free_port()
    lab = (BIN / "jupyter", "lab", "--no-browser", f"--port={port}", "--port-retries=0")
    options = (f"--IdentityProvider.token={TOKEN}", f"--ServerApp.root_dir={folder}")
    env = settings(LLM_PROVIDER="fake", JUPYTER_CONFIG_DIR=str(tmp_path / "jupyter"))
    env["PATH"] = f"{BIN}:{env['PATH']}"
    async with program(*lab, *options, env=env, cwd=folder, log=tmp_path / "lab.log"):
        await answering(port, "JupyterLab")
        _ = await page.goto(f"http://127.0.0.1:{port}/lab/tree/{notebook.name}?token={TOKEN}")
        await page.locator(".jp-Notebook .jp-Cell").first.wait_for()
        await page.get_by_text("| Idle").wait_for()
        await page.get_by_role("menuitem", name="Run", exact=True).click()
        await page.get_by_role("menuitemcheckbox", name="Run All Cells", exact=True).click()
        views = page.locator(".wz-widget")
        await views.first.locator(".wz-ended").first.wait_for()

        panel = views.last.get_by_role("region", name="Stepping")
        await panel.get_by_role("status").filter(has_text="Paused").wait_for()
        await panel.get_by_role("button", name="Step", exact=True).click()
        await panel.get_by_role("status").filter(has_text="takes turn 1").wait_for()
        await views.last.scroll_into_view_if_needed()
        watched.within = ".wz-widget"
        await watched.look("paused")
        await panel.get_by_role("button", name="Go on").click()
        await views.last.locator(".wz-ended").first.wait_for()
        await page.close()  # before its server goes, which JupyterLab would report
