# Asignaturas de la Universidad de Sevilla — ingeniería del software

- Fuente del catálogo: https://www.us.es/estudiar/que-estudiar/oferta-de-grados/grado-en-ingenieria-informatica-ingenieria-del-software#edit-group-plani
- Fuente de los campos específicos: ficha `/205XXXX` de cada asignatura.
- Plan consultado: 2026-12-08. Los profesores pueden cambiar por curso académico.
- Generación: `python scripts/generate_asignaturas_examples.py` desde el Dev Container.
- Formato: **un JSON por asignatura**, compatible con `validate_asignatura_json()`.
- Se incluyen 47 asignaturas; la lista puede actualizarse si cambia el plan.
- El seeder solo trabaja con estos archivos locales: no hace solicitudes HTTP.

El dataset cargado con `AsignaturaSeeder` se identifica expresamente como una **DEMO**.
Su DOI es **ficticio** (`10.1234/demo-asignaturas-ingenieria-software-us`), solo para
permitir mostrar las fichas en el Explore local (Explore filtra por DOI no nulo).
No representa una publicación en Zenodo ni debe utilizarse fuera de entornos de prueba.
