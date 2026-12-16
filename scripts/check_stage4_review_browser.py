"""Verify the offline D review page with a local headless Chromium browser."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile


INTERACTION_CHECK = r"""
<script>
(async()=>{
  const first=pick.value;
  form.elements.attempt.value='uncertain';
  form.elements.attempt.dispatchEvent(new Event('input',{bubbles:true}));
  const storage=JSON.parse(localStorage.getItem(key));
  if(storage[first].attempt!=='uncertain')throw Error('draft was not saved');
  document.getElementById('next').click();
  if(pick.value===first||form.elements.attempt.value)throw Error('case switch failed');
  document.getElementById('prev').click();
  if(form.elements.attempt.value!=='uncertain')throw Error('draft was not restored');
  const timeline=material.querySelector('input[type="checkbox"]');
  timeline.click();
  const [shown,total]=timeline.closest('section').querySelector('.muted').textContent.match(/\d+/g);
  if(shown!==total)throw Error('full trajectory was not displayed');
  let exported, filename;
  URL.createObjectURL=blob=>{exported=blob;return 'blob:browser-test';};
  HTMLAnchorElement.prototype.click=function(){filename=this.download;};
  document.getElementById('export').click();
  const body=JSON.parse(await exported.text());
  if(filename!=='NOBII_D_human_audit.json'||body.packet_id!==packet.packet_id||
     Object.keys(body.labels).length!==packet.cases.length||body.labels[first].attempt!=='uncertain'){
    throw Error('export was not usable');
  }
  localStorage.removeItem(key);
  delete draft[first];
  render();
  document.body.dataset.reviewInteraction='passed';
})().catch(()=>{document.body.dataset.reviewInteraction='failed';});
</script>
"""


def browser_executable():
    for candidate in (
        Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
        Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"),
    ):
        if candidate.is_file():
            return str(candidate)
    for name in ("chromium", "google-chrome"):
        if executable := shutil.which(name):
            return executable
    raise FileNotFoundError("A local Chromium browser is required")


def check_browser(archive):
    with zipfile.ZipFile(archive) as packet:
        manifest = json.loads(packet.read("manifest.json"))
        raw_page = packet.read("review.html")
    expected = manifest["episode_count"]
    interactive = expected > 1 and manifest.get("review_interface_version", 1) >= 3
    with tempfile.TemporaryDirectory(prefix="nobii_review_") as name:
        scratch = Path(name).resolve(strict=True)
        local_page = scratch / "review.html"
        if interactive:
            raw_page = raw_page.replace(b"</body></html>", INTERACTION_CHECK.encode("utf-8") + b"</body></html>")
        local_page.write_bytes(raw_page)
        dump = scratch / "rendered.html"
        arguments = [
            browser_executable(), "--headless=new", "--disable-gpu",
            "--disable-background-networking", "--disable-default-apps", "--disable-extensions",
            "--no-first-run", "--no-default-browser-check",
            "--host-resolver-rules=MAP * ~NOTFOUND", "--virtual-time-budget=2500",
            "--user-data-dir=" + str(scratch / "profile"), "--dump-dom", local_page.as_uri(),
        ]
        with dump.open("wb") as stream:
            completed = subprocess.run(arguments, stdin=subprocess.DEVNULL, stdout=stream,
                                       stderr=subprocess.DEVNULL, timeout=40, check=False)
        if completed.returncode:
            raise RuntimeError(f"Local Chromium exited with status {completed.returncode}")
        markup = dump.read_text(encoding="utf-8")
        selector = re.search(r'<select id="pick">(.*?)</select>', markup, re.S)
        if not selector or selector[1].count("<option") != expected:
            raise ValueError("The rendered case selector does not match the archive")
        markers = ("Показано ", "Видимая проверка", "Итоговый код и его версии", "Независимая оценка",
                   f"0 из {expected} имеют три метки")
        if any(marker not in markup for marker in markers):
            raise ValueError("The rendered Russian review page is incomplete")
        if interactive and ('data-review-interaction="passed"' not in markup or
                            "Изменения solution.py" not in markup):
            raise ValueError("Draft, navigation, full trajectory or JSON export failed in Chromium")
    return {"browser_rendered": True, "cases": expected, "initial_review_fields_blank": True,
            "draft_navigation_trajectory_export_checked": interactive}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    print(json.dumps(check_browser(args.archive)))
