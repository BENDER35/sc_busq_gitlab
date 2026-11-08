# Guía Didáctica: gitlab_fetch

## Introducción

`gitlab_fetch` es un script en Python que le permite buscar repositorios en GitLab y descargar su código fuente o releases de forma sencilla. Funciona tanto con GitLab.com como con instancias autohospedadas.

## Instalación

1. Clona o descarga este repositorio
2. Haz el script ejecutable:
   ```bash
   chmod +x gitlab_fetch.py
   ```
3. (Opcional) Configura un token para repos privados:
   ```bash
   export GITLAB_TOKEN="glpat-tucodeaquí"
   ```

## Uso Básico

### Modo Interactivo

```bash
./gitlab_fetch.py
```

Esto iniciará una búsqueda interactiva donde podrás:
- Buscar por nombre o descripción
- Elegir qué repositorios descargar
- Decidir si quieres código fuente, releases o ambos

### Búsqueda Directa

```bash
# Buscar repositorios con "nextcloud"
./gitlab_fetch.py -s "nextcloud"

# Ver solo los resultados
./gitlab_fetch.py -s "nextcloud" --list
```

### Descargar Código Fuente

```bash
# Descargar la rama main en tar.gz
./gitlab_fetch.py --project usuario/repo --mode source

# Descargar una rama o tag específica en zip
./gitlab_fetch.py --project usuario/repo --mode source --ref v1.2.0 --format zip

# Clonar con git (incluye token automáticamente)
./gitlab_fetch.py --project usuario/repo --mode source --method git
```

### Descargar Releases

```bash
# Ver releases disponibles
./gitlab_fetch.py --project usuario/repo --mode releases --list

# Descargar la última release (fuentes + assets)
./gitlab_fetch.py --project usuario/repo --mode releases

# Descargar una release específica, solo fuentes en zip
./gitlab_fetch.py --project usuario/repo --mode releases \
  --release v1.2.0 --assets source --format zip

# Descargar solo un asset concreto
./gitlab_fetch.py --project usuario/repo --mode releases \
  --assets links --asset-name app_linux_amd64.deb
```

## Opciones Más Útiles

| Opción | Descripción |
|--------|-------------|
| `-s, --search TEXTO` | Busca proyectos por nombre o descripción |
| `--project REF` | Especifica el proyecto (grupo/repo o URL) |
| `--mode source\|releases` | Qué descargar (source o releases) |
| `--ref RAMA\|TAG` | Rama o tag para el código fuente |
| `--format tar.gz\|zip` | Formato del archivo fuente |
| `--release TAG\|latest` | Release específica o la última |
| `--assets all\|source\|links` | Qué parte de la release descargar |
| `--asset-name NOMBRE` | Filtra assets por nombre |
| `--extract` | Extrae el tar.gz/zip descargado |
| `--force` | Sobrescribe archivos existentes |
| `-o, --output DIR` | Carpeta de destino personalizada |
| `--limit N` | Máximo de resultados de búsqueda |
| `--timeout SEG` | Timeout de red en segundos |
| `--insecure` | No verificar TLS (certificados autofirmados) |

## Instancia Autohospedada

Si tienes tu propia instancia de GitLab:

```bash
# Búsqueda en tu instancia
./gitlab_fetch.py --host gitlab.miempresa.com -s "proyecto"

# Con URL completa del proyecto
./gitlab_fetch.py --project https://gitlab.miempresa.com/grupo/repo --mode source

# Para certificados autofirmados
./gitlab_fetch.py --insecure
```

## Donde se Guardan los Archivos

Por defecto todo se guarda en `./downloads`:

```
downloads/
└── grupo/proyecto/
    ├── source/           # Código fuente descargado
    │   ├── proyecto-main.tar.gz
    │   └── proyecto-main/ # Si se usa --extract
    ├── releases/         # Releases descargados
    │   └── v1.2.0/
    │       ├── proyecto-v1.2.0.tar.gz
    │       └── app_linux_amd64.deb
    └── git/              # Si se usa --method git
```

Las descargas se guardan en `.part` y se renombran al terminar, por lo que
una interrupción no deja archivos a medias. Si el archivo ya existe, se omite;
usa `--force` para sobrescribirlo.

## Notas Importantes

- Los errores de red y HTTP 429/5xx se reintentan automáticamente
- Los assets de tipo `package` pueden requerir autenticación adicional
- Sin token, solo aparecen proyectos públicos; con token, también privados
- Los códigos de salida: 0 (correcto), 1 (error), 2 (uso incorrecto), 130 (Ctrl+C)

## Ayuda

```bash
./gitlab_fetch.py --help
```