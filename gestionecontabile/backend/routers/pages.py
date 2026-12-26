"""Pagine componibili (dashboard e analisi): ognuno ha le sue e puo'
condividerle. La configurazione (riquadri e filtri) e' un blob JSON gestito dal
frontend; i dati dei riquadri passano sempre dagli endpoint dei report, quindi
in una pagina condivisa ognuno vede solo cio' che puo' vedere."""
import json
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import access, db
from ..db import execute, fetchall, fetchone

router = APIRouter()


def _widgets(*specs):
    return [{'id': f'w{i}', 'type': kind, 'size': size} for i, (kind, size) in enumerate(specs, 1)]


# Pagine gia' pronte, create per chi non ne ha ancora nessuna.
_PRESETS = (
    ('Casa', 'casa', _widgets(('kpis', 3), ('categories', 2), ('pending', 1), ('balances', 1), ('trend', 2))),
    ('Analisi', 'analisi', _widgets(('kpis', 3), ('categories', 2), ('people', 1), ('compare', 3), ('merchants', 2), ('subscriptions', 1))),
)


def _person_id(request: Request) -> Optional[int]:
    person = access.get_current_person(request)
    return person['id'] if person else None


def _out(row: Dict[str, Any], person_id: Optional[int]) -> Dict[str, Any]:
    return {
        'id': row['id'],
        'name': row['name'],
        'shared': bool(row['shared']),
        'mine': row['owner_person_id'] == person_id,
        'config': json.loads(row['config_json']),
    }


def _fields(payload: Dict[str, Any]) -> tuple:
    name = str(payload.get('name') or '').strip()
    config = payload.get('config')
    if not name or not isinstance(config, dict) or not isinstance(config.get('widgets'), list):
        raise HTTPException(status_code=400, detail='Nome e riquadri obbligatori')
    return name[:80], int(bool(payload.get('shared'))), json.dumps(config)


def _insert(person_id: Optional[int], name: str, shared: int, config_json: str) -> int:
    cursor = db.conn.execute(
        'INSERT INTO pages (owner_person_id, name, shared, config_json) VALUES (?, ?, ?, ?)',
        (person_id, name, shared, config_json),
    )
    db.conn.commit()
    return cursor.lastrowid


def _own_page(page_id: int, person_id: Optional[int]) -> Dict[str, Any]:
    row = fetchone('SELECT * FROM pages WHERE id = ?', (page_id,))
    if row is None:
        raise HTTPException(status_code=404, detail='Not found')
    if row['owner_person_id'] != person_id:
        raise HTTPException(status_code=403, detail='La pagina e\' di un altro profilo')
    return row


@router.get('/api/pages')
def list_pages(request: Request):
    person_id = _person_id(request)
    if not fetchone('SELECT id FROM pages WHERE owner_person_id IS ?', (person_id,)):
        for name, preset, widgets in _PRESETS:
            _insert(person_id, name, 0, json.dumps({'preset': preset, 'period': 'month', 'widgets': widgets}))
    rows = fetchall(
        'SELECT * FROM pages WHERE owner_person_id IS ? OR shared = 1 ORDER BY (owner_person_id IS ?) DESC, id',
        (person_id, person_id),
    )
    return [_out(row, person_id) for row in rows]


@router.post('/api/pages')
def create_page(payload: Dict[str, Any], request: Request):
    person_id = _person_id(request)
    page_id = _insert(person_id, *_fields(payload))
    return JSONResponse(status_code=201, content=_out(fetchone('SELECT * FROM pages WHERE id = ?', (page_id,)), person_id))


@router.put('/api/pages/{page_id}')
def update_page(page_id: int, payload: Dict[str, Any], request: Request):
    person_id = _person_id(request)
    _own_page(page_id, person_id)
    execute('UPDATE pages SET name = ?, shared = ?, config_json = ? WHERE id = ?', (*_fields(payload), page_id))
    return _out(fetchone('SELECT * FROM pages WHERE id = ?', (page_id,)), person_id)


@router.delete('/api/pages/{page_id}')
def delete_page(page_id: int, request: Request):
    _own_page(page_id, _person_id(request))
    execute('DELETE FROM pages WHERE id = ?', (page_id,))
    return {'deleted': True}
