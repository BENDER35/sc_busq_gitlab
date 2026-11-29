# Guía didáctica: gitlab_fetch

[Español](README.md) · [English](README_EN.md) · [Bable/Asturianu](README_AST.md) · [Guía ES](GUIA_DIDACTICA.md) · [Guía EN](GUIA_DIDACTICA_EN.md) · [Guía AST](GUIA_DIDACTICA_AST.md)

## Objetivo

Aprender a usar `gitlab_fetch.py` paso a paso, entender qué hace cada opción y saber comprobar el resultado.

## Antes de empezar

An Python script to search for GitLab repositories and download their source code or releases.

## Paso 1. Preparar el entorno

```bash
git clone https://github.com/sc_busq_gitlab.git
cd sc_busq_gitlab
chmod +x gitlab_fetch.py
```

## Paso 2. Probar sin efectos

Ejecuta primero el modo de ayuda o simulación (si existe) y lee la salida:

```bash
./gitlab_fetch.py --help
```

## Paso 3. Ejecutar un caso real

```bash
chmod +x gitlab_fetch.py
./gitlab_fetch.py
./gitlab_fetch.py -s "nextcloud"
./gitlab_fetch.py -s "nextcloud" --list
./gitlab_fetch.py -s "nextcloud" --json | jq -r '.[].path_with_namespace'
./gitlab_fetch.py --project grupo/repo --mode source
```

## Paso 4. Verificar

- Revisa los archivos generados y la salida por terminal.
- Comprueba que no se han modificado archivos inesperados con `git status`.
- Si algo falla, vuelve a ejecutar con `--help` y revisa los requisitos.

## Ejercicios propuestos

1. Ejecuta el script con cada opción principal y anota la diferencia.
2. Cambia un parámetro y explica cómo cambia el resultado.
3. Restaura el estado inicial con `git checkout -- .`.

## Solución de problemas

| Síntoma | Acción |
|---|---|
| `Permission denied` | `chmod +x gitlab_fetch.py` |
| Falta un módulo de Python | `python3 -m pip install <módulo>` |
| El espejo no sincroniza | Comprueba los secretos `GITLAB_TOKEN` / `GH_TOKEN` |

## Glosario

- **script**: archivo con instrucciones para automatizar una tarea.
- **espejo**: copia idéntica del repositorio en otra plataforma.
- **dry-run**: simulación que no modifica nada.

Para más contexto: An Python script to search for GitLab repositories and download their source code or releases..
