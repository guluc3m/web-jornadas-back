# Backend Jornadas Técnicas

Backend de registro para las Jornadas Técnicas del Grupo de Usuarios de Linux UC3M. La aplicación
está compuesta por dos páginas (`api`- Admin view / `register` - Registro), y una API protegida
mediante JWTs para los endpoints de administrador, y otra pública para el registro y el correcto
funcionamiento de la página.

```
.
├── api                         # Admin protected site
│   ├── index.html
│   └── static
├── LICENSE
├── pyproject.toml
├── README.md
├── register                    # Register public site
│   ├── index.html
│   └── static
├── src
│   ├── docs                    # TODO: Specific documentation of the stack
│   ├── main
│   │   ├── __init__.py
│   │   ├── main.py             # Uvicorn / FastAPI entrypoint
│   │   ├── modules
│   │   │   ├── db.py           # DB module handler to access the SQLite DB
│   │   │   ├── __init__.py
│   │   ├── populate_table.py   # Handler to populate the table with the required info
│   └── unittest                # TODO: Backend API unittests
└── uv.lock
```

## Deployment

Dependencias:

- `python3`
- `uv`

Para lanzar la aplicación en un entorno de producción:

```sh
uv sync
uv run start
```

Y para popular la base de datos con los eventos disponibles:

```sh
uv run populate
```

> [!NOTE]
> El comando completo para rellenar las variables de entorno necesarias es:
>
> ```sh
> GUL_SUBADDRESS=/jornadas GUL_API_USER=<backend_user> GUL_API_PWD=<backend_password> uv run start
> ```

> [!TIP]
> En caso de tener un .env con las variables de entorno:
>
> ```sh
> export $(cat .env | xargs) && uv run start
> ```

Los datos están todos disponibles en `src/main/populate_table.py`, y en cada ejecución se reemplazan
los valores con los nuevamente definidos.

También se puede ejecutar de forma independiente, para actualizar uno solo de los eventos:

```sh
./populate_table.py --event_id 1 --event_name "Charla1" --speaker_name "Nombre1" --place "XX.XX.XX" --day "Dia 1" --t_init "1000" --t_end "1100"
```

---

Variables de entorno disponibles:

| Variable          | Uso                                                                                                            |
| ----------------- | -------------------------------------------------------------------------------------------------------------- |
| `SITE_SUBADDRESS` | Subdirección donde la página estará alojada. Necesario para poder acceder a los endpoints correctos de la API. |
| `API_TOKEN`       | Token de acceso al panel de administrador. Generar usando `openssl rand -hex 32`.                              |
| `API_WORKERS`     | Cantidad de workers disponibles en el nodo, los cuales accederán de forma simultánea a la DDBB.                |

## Development

Para desarrollar la aplicación, es lo mismo que para el deploy, pero puedes activar la recarga automática
en tiempo real con `GUL_RELOAD=1`:

```sh
GUL_RELOAD=1 uv run start
```

En producción `GUL_RELOAD` debe permanecer desactivado (valor por defecto `0`).
