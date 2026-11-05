# gitlab_fetch

Script en Python para **buscar repositorios en GitLab y descargar su código fuente o sus releases**.
Funciona con `gitlab.com` y con cualquier instancia autohospedada, y admite repos privados mediante token.

No necesita dependencias externas: solo la biblioteca estándar de Python 3.8 o superior.
`git` es opcional (solo si quieres clonar en vez de bajar un archivo).

## Uso rápido

```bash
chmod +x gitlab_fetch.py

# Modo interactivo: buscar, elegir repos y decidir qué bajar
./gitlab_fetch.py

# Buscar y luego elegir qué descargar
./gitlab_fetch.py -s "nextcloud"

# Solo ver los resultados
./gitlab_fetch.py -s "nextcloud" --list

# Resultados en JSON (útil para otros scripts)
./gitlab_fetch.py -s "nextcloud" --json | jq -r '.[].path_with_namespace'
```

En el modo interactivo, tras elegir uno o varios repositorios (por ejemplo `1,3-5` o `a` para todos), el script pregunta si quieres:

1. **Código fuente**: archivo `tar.gz`/`zip` de una rama o tag, o un `git clone`.
2. **Releases**: las fuentes de la release y/o sus assets adjuntos.
3. **Ambos**.

## Descargar sin interacción

### Código fuente

```bash
# Rama principal en tar.gz
./gitlab_fetch.py --project grupo/repo --mode source

# Una rama o tag concreta, en zip
./gitlab_fetch.py --project grupo/repo --mode source --ref v1.2.0 --format zip

# Clonar con git (incluye token automáticamente si es privado)
./gitlab_fetch.py --project grupo/repo --mode source --method git

# Varios proyectos
./gitlab_fetch.py --project grupo/repo1 --project grupo/repo2 --mode source
```

### Releases

```bash
# Ver releases disponibles
./gitlab_fetch.py --project grupo/repo --mode releases --list

# Última release: fuentes + todos los assets
./gitlab_fetch.py --project grupo/repo --mode releases

# Una release concreta, solo fuentes
./gitlab_fetch.py --project grupo/repo --mode releases \
  --release v1.2.0 --assets source --format zip

# Solo un asset concreto (se puede repetir --asset-name)
./gitlab_fetch.py --project grupo/repo --mode releases \
  --assets links --asset-name app_linux_amd64.deb
```

`--assets` acepta:

- `source`: solo el código fuente de la release.
- `links`: solo los assets adjuntos (binarios, paquetes, etc.).
- `all` (por defecto): fuentes y assets.

Si la release no tiene assets adjuntos, el script lo indica y descarga las fuentes.

## Repos privados y tokens

Crea un token en `Preferences → Access Tokens` de GitLab con permiso `read_api`
(y `read_repository` si vas a usar `--method git`). Después:

```bash
export GITLAB_TOKEN="glpat-xxxxxxxxxxxxxxxxxxxx"
./gitlab_fetch.py -s "mi proyecto privado"
```

También se puede pasar con `--token`, aunque la variable de entorno es más segura
(evita que el token quede en el historial del shell). Se admiten `GITLAB_TOKEN`,
`GITLAB_PRIVATE_TOKEN` o `--token`.

El token **solo se envía al host de GitLab configurado**. Si una descarga redirige
a otro dominio (por ejemplo, almacenamiento de objetos) o si un asset apunta a un
servidor externo, el token no se reenvía.

## Instancia autohospedada

```bash
./gitlab_fetch.py --host gitlab.miempresa.com -s "proyecto"
./gitlab_fetch.py --host https://gitlab.miempresa.com --project grupo/repo --mode releases --list

# También se puede pasar la URL completa del proyecto
./gitlab_fetch.py --project https://gitlab.miempresa.com/grupo/repo --mode source
```

Para instancias con certificado autofirmado: `--insecure`.
La variable `GITLAB_HOST` permite fijar la instancia por defecto.

## Dónde se guarda

Por defecto todo va a `./downloads` (cambiable con `-o/--output`):

```
downloads/
└── grupo/proyecto/
    ├── source/
    │   ├── proyecto-main.tar.gz
    │   └── proyecto-main/            # con --extract
    ├── releases/
    │   └── v1.2.0/
    │       ├── proyecto-v1.2.0.tar.gz
    │       └── app_linux_amd64.deb
    └── git/                          # con --method git
```

Las descargas se hacen a un archivo `.part` y se renombran al terminar, así que
una interrupción no deja archivos a medias con el nombre final. Si el archivo ya
existe se omite; usa `--force` para sobrescribirlo.

## Opciones útiles

| Opción | Descripción |
| --- | --- |
| `-s, --search TEXTO` | Busca proyectos por nombre/descripción. |
| `--project REF` | Proyecto (`grupo/repo` o URL); repetible o separado por comas. |
| `--mode source\|releases` | Qué descargar. Si se omite, se pregunta. |
| `--ref RAMA\|TAG` | Rama/tag para el código fuente. |
| `--format tar.gz\|zip` | Formato del archivo fuente. |
| `--method archive\|git` | Archivo comprimido o `git clone`. |
| `--release TAG\|latest` | Release a descargar. |
| `--assets all\|source\|links` | Qué parte de la release bajar. |
| `--asset-name NOMBRE` | Filtra assets por nombre; repetible. |
| `--list` | Solo lista resultados o releases. |
| `--json` | Salida JSON y termina (búsqueda o releases). |
| `--extract` | Extrae el tar.gz/zip descargado. |
| `--force` | Sobrescribe archivos existentes. |
| `-o, --output DIR` | Carpeta de destino. |
| `--limit N` | Máximo de resultados de búsqueda (20 por defecto). |
| `--timeout SEG` | Timeout de red (60 s por defecto). |
| `--insecure` | No verificar TLS (certificados autofirmados). |

## Notas

- Se reintentan automáticamente los errores de red y los HTTP `429/5xx`,
  respetando `Retry-After` cuando existe.
- Los assets de tipo `package` en releases pueden apuntar a una página del
  registro de paquetes en vez de a un archivo directo; en ese caso GitLab puede
  requerir autenticación adicional y el enlace no se descargará como binario.
- La búsqueda usa la API pública de GitLab. Sin token, solo aparecen proyectos
  públicos; con token, también los privados a los que tengas acceso.
- Códigos de salida: `0` correcto, `1` error de red/API/proyecto, `2` uso
  incorrecto, `130` cancelado con Ctrl+C.

## Ayuda

```bash
./gitlab_fetch.py --help
```
