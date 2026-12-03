"""Export the course using an existing CU LMS session. Run with Python 3."""
import hashlib
import html
import json
import os
import re
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

COURSE = 1389
API = "https://my.centraluniversity.ru/api/micro-lms"
ROOT = Path(__file__).resolve().with_name("lms")
COOKIES = Path.home() / ".config/cu-lms/cookies.json"
LINK = re.compile(r'https?://[^\s<>"\\]+')
RETRYABLE = {408, 429, 500, 502, 503, 504}
DRIVE_FILES = {
    "1vAa0_EFlE02zBHriSQTj3bu2oYgHR78O": ("test_raw.fif", 128461306),
    "1wDBdCjlOhVCLi7r5-m7J8Xq6pPNy2_no": ("eeg_seminar.h5", 3947596),
    "1g_aXDQOyx93jquT3dyn8_b3EPImzbG9z": ("session.h5", 12899072),
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def retry(operation):
    for delay in (1, 3, 0):
        try:
            return operation()
        except (URLError, OSError) as exc:
            if not delay or (isinstance(exc, HTTPError) and exc.code not in RETRYABLE):
                raise
            time.sleep(delay)


def get(cookie, endpoint, **params):
    url = API + endpoint
    if params:
        url += "?" + urlencode(params)
    request = Request(url, headers={"Cookie": cookie, "User-Agent": "Mozilla/5.0"})

    def read():
        with build_opener(NoRedirect()).open(request, timeout=30) as response:
            return json.load(response)

    return retry(read)


def write_json(path, data):
    temporary = path.with_suffix(path.suffix + ".part")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def values(data):
    if isinstance(data, dict):
        for value in data.values():
            yield from values(value)
    elif isinstance(data, list):
        for value in data:
            yield from values(value)
    elif isinstance(data, str):
        yield data


def attachments(data):
    if isinstance(data, dict):
        if {"filename", "version", "length"} <= data.keys():
            yield data
        for value in data.values():
            yield from attachments(value)
    elif isinstance(data, list):
        for value in data:
            yield from attachments(value)


def read_page(cookie, theme, page):
    page_id = page["id"]
    directory = ROOT / str(theme["id"]) / str(page_id)
    directory.mkdir(parents=True, exist_ok=True)
    items = []
    while True:
        response = get(cookie, f"/longreads/{page_id}/materials", offset=len(items))
        items.extend(response["items"])
        if len(items) >= response["paging"]["totalCount"]:
            break
        if not response["items"]:
            raise ValueError(f"пустая порция материалов для страницы {page_id}")
    write_json(directory / "materials.json", items)
    return {
        "theme": theme["name"],
        "id": page_id,
        "name": page["name"],
        "path": str(directory.relative_to(ROOT)),
        "items": len(items),
        "links": sorted({
            match.rstrip(".,);]")
            for value in values(items)
            for match in LINK.findall(html.unescape(value))
        }),
    }, list(attachments(items))


def download_file(path, length, get_url):
    temporary = path.with_suffix(path.suffix + ".part")

    def download():
        url = get_url()
        if urlsplit(url).scheme != "https":
            raise ValueError("ссылка на вложение использует протокол, отличный от HTTPS")
        with urlopen(url, timeout=60) as response, temporary.open("wb") as target:
            shutil.copyfileobj(response, target)
        if temporary.stat().st_size != length:
            raise OSError("размер файла отличается от размера в источнике")
        temporary.replace(path)

    try:
        if not path.is_file() or path.stat().st_size != length:
            retry(download)
        return {"name": path.name, "path": str(path.relative_to(ROOT)), "bytes": length}
    except HTTPError as exc:
        return {"name": path.name, "error": f"HTTP {exc.code}"}
    except (OSError, ValueError, KeyError) as exc:
        return {"name": path.name, "error": type(exc).__name__}
    finally:
        temporary.unlink(missing_ok=True)


def fetch_file(cookie, directory, entry):
    name = Path(entry.get("name") or entry["filename"]).name
    version = entry["version"]
    file_id = hashlib.sha256(f"{entry['filename']}:{version}".encode()).hexdigest()[:12]
    path = directory / f"{file_id}-{name}"

    def get_url():
        return get(cookie, "/content/download-link", filename=entry["filename"], version=version)["url"]

    return {**download_file(path, entry["length"], get_url), "name": name}


def fetch_drive_file(directory, file_id):
    name, length = DRIVE_FILES[file_id]

    def get_url():
        return "https://drive.usercontent.google.com/download?" + urlencode({
            "id": file_id, "export": "download", "confirm": "t",
        })

    return download_file(directory / name, length, get_url)


def write_catalog(rows):
    lines = ["# Нейронауки и нейроинтерфейсы", ""]
    current_theme = None
    for row in rows:
        if row.get("theme") != current_theme:
            current_theme = row["theme"]
            lines += [f"## {current_theme}", ""]
        lines += [f"### {row['name']}", ""]
        if "error" in row:
            lines += [f"Ошибка выгрузки: {row['error']}", ""]
            continue
        lines += [f"[Текст, задания и метаданные]({row['path']}/materials.json)", ""]
        for file in row["files"] + row["drive_files"]:
            name = file["name"]
            if "path" in file:
                lines += [f"- [{name}]({quote(file['path'])})"]
            else:
                lines += [f"- {name}, ошибка выгрузки {file['error']}"]
        for url in row["links"]:
            if "/invite/" not in urlsplit(url).path:
                lines += [f"- <{url}>"]
        lines.append("")
    (ROOT / "README.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    ROOT.mkdir(mode=0o700, exist_ok=True)
    records = json.loads(COOKIES.read_text(encoding="utf-8"))["cookies"]
    cookie = "; ".join(f"{item['name']}={item['value']}" for item in records)
    overview = get(cookie, f"/courses/{COURSE}/overview")
    write_json(ROOT / "overview.json", overview)
    pages = [(theme, page) for theme in overview["themes"] for page in theme["longreads"]]
    result = []
    missing = 0

    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = [pool.submit(read_page, cookie, theme, page) for theme, page in pages]
        for (theme, page), job in zip(pages, jobs):
            try:
                row, files = job.result()
            except (OSError, ValueError, KeyError) as exc:
                error = f"HTTP {exc.code}" if isinstance(exc, HTTPError) else type(exc).__name__
                result.append({"theme": theme["name"], "id": page["id"], "name": page["name"], "error": error})
                missing += 1
                continue
            unique = {(entry["filename"], entry["version"]): entry for entry in files}
            row["file_jobs"] = [
                pool.submit(fetch_file, cookie, ROOT / row["path"], entry)
                for entry in unique.values()
            ]
            row["drive_jobs"] = [
                pool.submit(fetch_drive_file, ROOT / row["path"], file_id)
                for file_id in DRIVE_FILES
                if any(urlsplit(url).path.startswith(f"/file/d/{file_id}/") for url in row["links"])
            ]
            result.append(row)

        for row in result:
            if "file_jobs" in row:
                row["files"] = [job.result() for job in row.pop("file_jobs")]
                row["drive_files"] = [job.result() for job in row.pop("drive_jobs")]
                missing += sum("error" in file for file in row["files"] + row["drive_files"])

    write_json(ROOT / "index.json", result)
    write_catalog(result)
    downloaded = sum("path" in file for row in result for file in row.get("files", []))
    drive_downloaded = sum("path" in file for row in result for file in row.get("drive_files", []))
    print(f"Google Drive: {drive_downloaded}.")
    print(f"Страниц: {sum('items' in row for row in result)}/{len(pages)}. Вложений: {downloaded}. Ошибок: {missing}.", flush=True)
    return bool(missing)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        sys.exit(main())
    except HTTPError as error:
        sys.exit(f"LMS вернула HTTP {error.code}")
    except (OSError, ValueError, KeyError) as error:
        sys.exit(f"Выгрузка не началась: {type(error).__name__}")
