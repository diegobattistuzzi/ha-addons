from typing import Any, Dict

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from .. import db
from ..db import execute, fetchall, fetchone

router = APIRouter()


@router.get('/api/projects')
def list_projects():
    return fetchall('SELECT * FROM projects ORDER BY start_date DESC, name')


@router.get('/api/projects/{project_id}')
def get_project(project_id: int):
    project = fetchone('SELECT * FROM projects WHERE id = ?', (project_id,))
    if project is None:
        raise HTTPException(status_code=404, detail='Not found')
    return project


@router.post('/api/projects')
def create_project(payload: Dict[str, Any]):
    if not payload.get('name', '').strip():
        raise HTTPException(status_code=400, detail='Nome obbligatorio')
    cursor = db.conn.execute(
        'INSERT INTO projects (name, note, color, icon, start_date, end_date) VALUES (?, ?, ?, ?, ?, ?)',
        (
            payload['name'].strip(),
            payload.get('note'),
            payload.get('color'),
            payload.get('icon'),
            payload.get('startDate'),
            payload.get('endDate'),
        ),
    )
    db.conn.commit()
    return JSONResponse(status_code=201, content=fetchone('SELECT * FROM projects WHERE id = ?', (cursor.lastrowid,)))


@router.put('/api/projects/{project_id}')
def update_project(project_id: int, payload: Dict[str, Any]):
    project = fetchone('SELECT * FROM projects WHERE id = ?', (project_id,))
    if project is None:
        raise HTTPException(status_code=404, detail='Not found')
    if payload.get('name') is not None and not payload['name'].strip():
        raise HTTPException(status_code=400, detail='Nome obbligatorio')

    execute(
        'UPDATE projects SET name = ?, note = ?, color = ?, icon = ?, start_date = ?, end_date = ?, is_active = ? WHERE id = ?',
        (
            payload.get('name', project['name']).strip() if payload.get('name') is not None else project['name'],
            payload.get('note', project['note']),
            payload.get('color', project['color']),
            payload.get('icon', project['icon']),
            payload.get('startDate', project['start_date']),
            payload.get('endDate', project['end_date']),
            int(bool(payload.get('isActive', project['is_active']))),
            project_id,
        ),
    )
    return fetchone('SELECT * FROM projects WHERE id = ?', (project_id,))


@router.delete('/api/projects/{project_id}')
def delete_project(project_id: int):
    """Elimina davvero il progetto: le transazioni che lo usavano restano, ma
    senza progetto (stesso comportamento di delete_category per category_id)."""
    execute('UPDATE transactions SET project_id = NULL WHERE project_id = ?', (project_id,))
    execute('DELETE FROM projects WHERE id = ?', (project_id,))
    return JSONResponse(status_code=204, content=None)
