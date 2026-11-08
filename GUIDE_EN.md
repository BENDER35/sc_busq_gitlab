# Didactic Guide: gitlab_fetch

## Introduction

`gitlab_fetch` is a Python script that allows you to search for GitLab repositories and easily download their source code or releases. It works with both GitLab.com and self-hosted instances.

## Installation

1. Clone or download this repository
2. Make the script executable:
   ```bash
   chmod +x gitlab_fetch.py
   ```
3. (Optional) Set up a token for private repositories:
   ```bash
   export GITLAB_TOKEN="glpat-yourcodehere"
   ```

## Basic Usage

### Interactive Mode

```bash
./gitlab_fetch.py
```

This will start an interactive search where you can:
- Search by name or description
- Choose which repositories to download
- Decide whether you want source code, releases, or both

### Direct Search

```bash
# Search for repositories with "nextcloud"
./gitlab_fetch.py -s "nextcloud"

# View results only
./gitlab_fetch.py -s "nextcloud" --list
```

### Downloading Source Code

```bash
# Download main branch in tar.gz
./gitlab_fetch.py --project usuario/repo --mode source

# Download specific branch or tag in zip
./gitlab_fetch.py --project usuario/repo --mode source --ref v1.2.0 --format zip

# Clone with git (includes token automatically)
./gitlab_fetch.py --project usuario/repo --mode source --method git
```

### Downloading Releases

```bash
# View available releases
./gitlab_fetch.py --project usuario/repo --mode releases --list

# Download latest release (sources + assets)
./gitlab_fetch.py --project usuario/repo --mode releases

# Download specific release, only sources in zip
./gitlab_fetch.py --project usuario/repo --mode releases \
  --release v1.2.0 --assets source --format zip

# Download a specific asset only
./gitlab_fetch.py --project usuario/repo --mode releases \
  --assets links --asset-name app_linux_amd64.deb
```

## Useful Options

| Option | Description |
|--------|-------------|
| `-s, --search TEXTO` | Search projects by name or description |
| `--project REF` | Specify the project (grupo/repo or URL) |
| `--mode source\|releases` | What to download (source or releases) |
| `--ref BRANCH\|TAG` | Branch or tag for source code |
| `--format tar.gz\|zip` | Source file format |
| `--release TAG\|latest` | Specific release or latest |
| `--assets all\|source\|links` | What part of the release to download |
| `--asset-name NAME` | Filter assets by name |
| `--extract` | Extract downloaded tar.gz/zip |
| `--force` | Overwrite existing files |
| `-o, --output DIR` | Custom destination folder |
| `--limit N` | Maximum search results |
| `--timeout SEG` | Network timeout in seconds |
| `--insecure` | Don't verify TLS (self-signed certificates) |

## Self-hosted Instance

If you have your own GitLab instance:

```bash
# Search in your instance
./gitlab_fetch.py --host gitlab.miempresa.com -s "project"

# With full project URL
./gitlab_fetch.py --project https://gitlab.miempresa.com/grupo/repo --mode source

# For self-signed certificates
./gitlab_fetch.py --insecure
```

## Where Files Are Saved

By default, everything is saved in `./downloads`:

```
downloads/
└── grupo/proyecto/
    ├── source/           # Downloaded source code
    │   ├── proyecto-main.tar.gz
    │   └── proyecto-main/ # If --extract is used
    ├── releases/         # Downloaded releases
    │   └── v1.2.0/
    │       ├── proyecto-v1.2.0.tar.gz
    │       └── app_linux_amd64.deb
    └── git/              # If --method git is used
```

Downloads are saved as `.part` files and renamed upon completion, so
an interruption does not leave partially named files with the final name. If the
file already exists, it is skipped; use `--force` to overwrite it.

## Important Notes

- Network errors and HTTP 429/5xx are automatically retried
- Release assets of type `package` may require additional authentication
- Without a token, only public projects appear; with a token, private projects you have access to are also shown
- Exit codes: 0 (correct), 1 (error), 2 (incorrect use), 130 (Ctrl+C)

## Help

```bash
./gitlab_fetch.py --help
```