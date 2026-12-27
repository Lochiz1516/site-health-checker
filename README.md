# Site Health Checker

A Python command-line tool that crawls a website and reports broken links, SEO problems and missing security headers, with a score out of 100.

## What it does

- **Crawls quickly but politely.** Several requests run at once, with a delay between requests to the same host. It follows `robots.txt`.
- **Checks links**, both inside the site and to other sites.
- **Checks SEO basics:** titles, descriptions, headings, language, mobile viewport, image alt text, duplicates, `robots.txt` and sitemap.
- **Checks security basics:** HTTPS, common security headers, cookies and mixed content.
- **Compares scans.** Each scan is saved, and the next one shows what is new and what was fixed.
- **Writes a report** as a single HTML file, with a suggested fix for each problem.

## Install

You need Python 3.10 or newer.

```sh
git clone https://github.com/Lochiz1516/site-health-checker.git
cd site-health-checker
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install .
```

## Use

```sh
site-health https://example.com
```

The results are printed, and the HTML and JSON reports are saved in `reports/`.

| Option | Meaning | Default |
|---|---|---|
| `--max-pages N` | Most internal URLs, and most external links, to check | 100 |
| `--concurrency N` | Requests in progress at once (1 to 20) | 5 |
| `--delay S` | Seconds between requests to the same host | 0.2 |
| `--timeout S` | Seconds to wait for a response | 10 |
| `--no-external` | Skip links to other sites | off |
| `--output FOLDER` | Where to save reports | `reports` |
| `--fail-under N` | Exit with code 1 if the score is below N | off |

Exit codes: `0` finished, `1` score below `--fail-under`, `2` the scan could not run.

Only scan sites you own or have permission to test.

### Try the demo

The repository includes a small website with deliberate mistakes:

```sh
python -m http.server 8000 --bind 127.0.0.1 -d examples/demo_site
```

Then, in a second terminal:

```sh
site-health http://localhost:8000
```

## How the score works

Links, SEO and security each start at 100. Each kind of problem removes points once:

| Severity | Points |
|---|---|
| High | up to 40 |
| Medium | up to 20 |
| Low | up to 8 |
| Info | 0 |

A link or SEO problem on one page costs about half its points, rising to all of them if it affects every page. Security problems always cost the full amount. The overall score is 35% links, 35% SEO and 30% security. These weights are my own judgement, not an industry standard.

## How it is organised

| File | Job |
|---|---|
| `crawler.py` | Fetches pages, follows links, limits speed |
| `checks.py` | Turns pages into a list of issues |
| `scoring.py` | Turns issues into scores |
| `history.py` | Saves and compares scans |
| `report.py` | Writes the text and HTML reports |
| `cli.py` | Reads the command and runs the steps |

## Tests

```sh
pip install -e ".[dev]"
ruff check .
pytest
```

The tests use a pretend website, so they need no internet connection. GitHub Actions runs them on every push to `main` and every pull request.

## Limits

- It does not run JavaScript, so content added by scripts is not seen.
- Security headers are only checked on the start page.
- It is not a full security audit.
- Some sites refuse automated requests. Those links are listed as unverified, not broken.

## License

MIT
