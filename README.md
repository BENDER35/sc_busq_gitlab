# Mirror Status
- GitHub: https://github.com/BENDER35/sc_busq_gitlab
- GitLab: https://gitlab.com/BENDER_5000/sc_busq_gitlab

This project is mirrored between GitHub and GitLab for backup and accessibility.


An Python script to **search for GitLab repositories and download their source code or releases**.

Works with `gitlab.com` and any self-hosted instance, and supports private repositories via token.

No external dependencies required: only Python 3.8 standard library.
`git` is optional (only if you want to clone instead of downloading a file).

## Quick Usage

```bash
chmod +x gitlab_fetch.py

# Interactive mode: search, choose repos and decide what to download
./gitlab_fetch.py

# Search and then choose what to download
./gitlab_fetch.py -s "nextcloud"

# Only view results
./gitlab_fetch.py -s "nextcloud" --list

# Results in JSON (useful for other scripts)
./gitlab_fetch.py -s "nextcloud" --json | jq -r '.[].path_with_namespace'
```

In interactive mode, after choosing one or more repositories (e.g. `1,3-5` or `a` for all), the script asks if you want:

1. **Source code**: `tar.gz`/`zip` file of a branch or tag, or a `git clone`.
2. **Releases**: the release sources and/or their attached assets.
3. **Both**.

## Download Without Interaction

### Source code

```bash
# Main branch in tar.gz
./gitlab_fetch.py --project grupo/repo --mode source

# Specific branch or tag, in zip
./gitlab_fetch.py --project grupo/repo --mode source --ref v1.2.0 --format zip

# Clone with git (includes token automatically if private)
./gitlab_fetch.py --project grupo/repo --mode source --method git

# Multiple projects
./gitlab_fetch.py --project grupo/repo1 --project grupo/repo2 --mode source
```

### Releases

```bash
# View available releases
./gitlab_fetch.py --project grupo/repo --mode releases --list

# Latest release: sources + all assets
./gitlab_fetch.py --project grupo/repo --mode releases

# Specific release, only sources
./gitlab_fetch.py --project grupo/repo --mode releases \
  --release v1.2.0 --assets source --format zip

# Only a specific asset (can be repeated with --asset-name)
./gitlab_fetch.py --project grupo/repo --mode releases \
  --assets links --asset-name app_linux_amd64.deb
```

`--assets` accepts:

- `source`: only the release source code.
- `links`: only attached assets (binaries, packages, etc.).
- `all` (default): sources and assets.

If the release has no attached assets, the script indicates this and downloads the sources.

## Private Repositories and Tokens

Create a token in `Preferences → Access Tokens` of GitLab with `read_api` permission
(and `read_repository` if you will use `--method git`). Then:

```bash
export GITLAB_TOKEN="glpat-xxxxxxxxxxxxxxxxxxxx"
./gitlab_fetch.py -s "mi proyecto privado"
```

You can also pass it with `--token`, although the environment variable is more secure
(avoids the token ending up in shell history). `GITLAB_TOKEN`, `GITLAB_PRIVATE_TOKEN` or `--token` are accepted.

The token **is only sent to the configured GitLab host**. If a download redirects
to another domain (e.g., object storage) or if an asset points to an external server,
the token will not be forwarded.

## Self-hosted Instance

```bash
./gitlab_fetch.py --host gitlab.miempresa.com -s "proyecto"
./gitlab_fetch.py --host https://gitlab.miempresa.com --project grupo/repo --mode releases --list

# You can also pass the full project URL
./gitlab_fetch.py --project https://gitlab.miempresa.com/grupo/repo --mode source
```

For instances with self-signed certificates: `--insecure`.
The `GITLAB_HOST` environment variable allows setting the default instance.

## Where it is Saved

By default everything goes to `./downloads` (changeable with `-o/--output`):

```
downloads/
└── grupo/proyecto/
    ├── source/
    │   ├── proyecto-main.tar.gz
    │   └── proyecto-main/            # with --extract
    ├── releases/
    │   └── v1.2.0/
    │       ├── proyecto-v1.2.0.tar.gz
    │       └── app_linux_amd64.deb
    └── git/                          # with --method git
```

Downloads are made to a `.part` file and renamed upon completion, so
an interruption does not leave partially named files with the final name. If the
file already exists it is skipped; use `--force` to overwrite it.

## Useful Options

| Option | Description |
| --- | --- |
| `-s, --search TEXTO` | Search projects by name/description. |
| `--project REF` | Project (`grupo/repo` or URL); repeatable or comma-separated. |
| `--mode source\|releases` | What to download. If omitted, it asks. |
| `--ref BRANCH\|TAG` | Branch/tag for source code. |
| `--format tar.gz\|zip` | Source file format. |
| `--method archive\|git` | Compressed file or `git clone`. |
| `--release TAG\|latest` | Release to download. |
| `--assets all\|source\|links` | What part of the release to download. |
| `--asset-name NAME` | Filter assets by name; repeatable. |
| `--list` | Only list results or releases. |
| `--json` | Output JSON and end (search or releases). |
| `--extract` | Extract downloaded tar.gz/zip. |
| `--force` | Overwrite existing files. |
| `-o, --output DIR` | Destination folder. |
| `--limit N` | Maximum search results (20 by default). |
| `--timeout SEG` | Network timeout (60 s by default). |
| `--insecure` | Don't verify TLS (self-signed certificates). |

## Notes

- Network errors and HTTP `429/5xx` are automatically retried,
  respecting `Retry-After` when present.
- Release assets of type `package` may point to a registration page
  instead of a direct file; in that case GitLab may require additional authentication
  and the link will not download as binary.
- The search uses the public GitLab API. Without a token, only public projects appear;
  with a token, private projects you have access to are also shown.
- Exit codes: `0` correct, `1` network/API/project error, `2` incorrect use, `130` cancelled with Ctrl+C.

## Help

```bash
./gitlab_fetch.py --help
```

## Uso en Windows

- **WSL2 (recomendado):** `wsl --install`, después abre Ubuntu y ejecuta los scripts `.sh` como en Linux.
- **PowerShell nativo:** los scripts de espejo tienen versión `.ps1` en `scripts/`:

```powershell
$env:GITLAB_TOKEN = "tu-token-de-gitlab"
.\scripts\mirror-to-gitlab.ps1
$env:GH_TOKEN = "tu-token-de-github"
.\scripts\mirror-to-github.ps1
```

- Si el script principal solo existe en Bash, ejecútalo desde WSL o Git Bash.


## Uso en Android

- **Termux (recomendado):** instala Termux desde F-Droid y ejecuta `pkg update && pkg install git openssh`; después clona el repositorio con `git clone <url>`.
- **Scripts de espejo para Termux:** están en `scripts/` con el sufijo `.termux.sh`:

```bash
export GITLAB_TOKEN="tu-token-de-gitlab"
./scripts/mirror-to-gitlab.termux.sh
export GH_TOKEN="tu-token-de-github"
./scripts/mirror-to-github.termux.sh
```

- Los scripts `.sh` originales también funcionan en Termux. Si alguna herramienta requiere escritorio, usa `proot-distro install ubuntu`.


## Versión Windows (.NET)

El espejo también está implementado en C#/.NET 10 en `dotnet/MirrorNet`:

```powershell
cd dotnet\MirrorNet
dotnet publish -c Release -r win-x64 --self-contained false
$env:GITLAB_TOKEN = "tu-token-de-gitlab"
.\bin\Release\net10.0\win-x64\publish\MirrorNet.exe --to=gitlab
$env:GH_TOKEN = "tu-token-de-github"
.\bin\Release\net10.0\win-x64\publish\MirrorNet.exe --to=github
```

Los repositorios de destino ya vienen configurados en `mirror.json`; también puedes indicarlos con `--repo=owner/name.git`.

<!-- PLATAFORMAS:INICIO -->
## Plataformas: Windows · Android (APK) · Termux y espejo GitHub <-> GitLab

| Plataforma | Versión en este repo | Uso |
|---|---|---|
| Linux | Programa principal del repo (`gitlab_fetch.py`) | Ejecuta el programa como indica el README principal |
| Windows | `windows/sc-busq-gitlab.cmd` / `windows/sc-busq-gitlab.ps1` | `powershell -ExecutionPolicy Bypass -File windows\sc-busq-gitlab.ps1 --list` · `windows\sc-busq-gitlab.cmd` |
| Android (APK) | `android/sc-busq-gitlab.apk` (WebView + puente a Termux) | Instala el APK y pulsa «Ejecutar en Termux» (requiere Termux de F-Droid) |
| Termux | `termux/sc-busq-gitlab.sh` | `bash termux/sc-busq-gitlab.sh --install` · `bash termux/sc-busq-gitlab.sh --list` · `bash termux/sc-busq-gitlab.sh --run 1` |

- **Espejo bidireccional automático:** GitHub: https://github.com/BENDER35/sc_busq_gitlab · GitLab: https://gitlab.com/BENDER_5000/sc_busq_gitlab
- GitLab → GitHub: *push mirror* nativo de GitLab (Settings → Repository → Mirroring) + respaldo `mirror-pull-gitlab.yml`.
- GitHub → GitLab: workflow `mirror-to-gitlab.yml` + `scripts/mirror.sh --to gitlab` (sin `--force`; si diverge, avisa).
- Verificar sin escribir: `bash scripts/mirror.sh --to gitlab --verify` y `bash scripts/mirror.sh --to github --verify`.
- Detalle completo y comandos de compilación: [`PLATAFORMAS.md`](PLATAFORMAS.md).
<!-- PLATAFORMAS:FIN -->
