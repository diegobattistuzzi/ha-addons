import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from .. import access, analysis_rules, db
from ..db import execute, fetchall, fetchone
from ..util import ensure_int

router = APIRouter()

# Frammento SQL riusato in tutti i report/aggregati spese-entrate: esclude i
# 'transfer' (gia' cosi' prima) e i checkpoint 'opening_balance' (saldo
# iniziale annuale, vedi accounts._compute_account_balances) - ne' gli uni ne'
# gli altri sono spese/entrate reali. Sicuro anche quando la join su categories
# e' una LEFT JOIN (c.type puo' essere NULL) o una JOIN normale (mai NULL, il
# ramo IS NULL resta innocuo).
_NON_SPEND_TYPES_SQL = "(c.type IS NULL OR c.type NOT IN ('transfer', 'opening_balance'))"


def _period_expense_income(pattern: str, vis_clause_t: str, vis_args_t: tuple, account_clause: str = '', account_args: tuple = ()) -> Dict[str, float]:
    """Totali spese/entrate per un periodo (usato per il confronto mese/anno
    precedente): stessa logica di calcolo di report_summary (esclude i
    'transfer' e rispetta la visibilita' personale/famiglia), ma senza il
    dettaglio per categoria - qui serve solo il totale."""
    row = fetchone(
        'SELECT '
        'COALESCE(SUM(CASE WHEN t.amount<0 THEN ABS(t.amount) ELSE 0 END),0) AS total_expenses, '
        'COALESCE(SUM(CASE WHEN t.amount>0 THEN t.amount ELSE 0 END),0) AS total_income '
        'FROM transactions t LEFT JOIN categories c ON c.id = t.category_id '
        f"WHERE t.date LIKE ? AND t.is_confirmed=1 AND {_NON_SPEND_TYPES_SQL} AND {vis_clause_t}{account_clause}",
        (pattern,) + vis_args_t + account_args,
    )
    return {'total_expenses': row['total_expenses'], 'total_income': row['total_income']}


@router.get('/api/reports/summary')
def report_summary(request: Request):
    month = request.query_params.get('month') or datetime.utcnow().strftime('%Y-%m')
    account_id = ensure_int(request.query_params.get('accountId'))
    return _report_summary_data(request, month, account_id)


def _report_summary_data(request: Request, month: str, account_id: Optional[int]) -> Dict[str, Any]:
    """Dati aggregati del riepilogo mensile: estratta da report_summary cosi'
    puo' essere richiamata anche da /api/ai/summary con un month/accountId
    che arrivano dal body invece che dalla query string."""
    pattern = f'{month}%'
    year_pattern = f'{month[:4]}%'
    current_person = access.get_current_person(request)
    vis_clause_t, vis_args_t = access.transaction_visibility(current_person, alias='t')
    account_clause = ' AND t.account_id = ?' if account_id else ''
    account_args = (account_id,) if account_id else ()
    # Mese precedente: sottrarre un giorno dal primo del mese corrente da'
    # sempre l'ultimo giorno del mese precedente, gestendo correttamente anche
    # il cambio di anno (es. gennaio -> dicembre dell'anno prima) senza dover
    # calcolare a mano i giorni per ogni mese.
    year_n, month_n = int(month[:4]), int(month[5:7])
    previous_month_str = (datetime(year_n, month_n, 1) - timedelta(days=1)).strftime('%Y-%m')
    previous_year_month_str = f'{year_n - 1}-{month[5:7]}'
    previous_month = _period_expense_income(f'{previous_month_str}%', vis_clause_t, vis_args_t, account_clause, account_args)
    previous_year_same_month = _period_expense_income(f'{previous_year_month_str}%', vis_clause_t, vis_args_t, account_clause, account_args)
    # Le transazioni categoria 'transfer' (es. pagamento carta di credito verso il
    # conto di appoggio) non sono spese reali: la spesa e' gia' contata sulla carta.
    totals = fetchone(
        'SELECT '
        'COALESCE(SUM(CASE WHEN t.date LIKE ? AND t.amount<0 THEN ABS(t.amount) ELSE 0 END),0) AS total_expenses, '
        'COALESCE(SUM(CASE WHEN t.date LIKE ? AND t.amount>0 THEN t.amount ELSE 0 END),0) AS total_income, '
        'COALESCE(SUM(CASE WHEN t.amount<0 THEN ABS(t.amount) ELSE 0 END),0) AS total_expenses_year, '
        'COALESCE(SUM(CASE WHEN t.amount>0 THEN t.amount ELSE 0 END),0) AS total_income_year '
        'FROM transactions t LEFT JOIN categories c ON c.id = t.category_id '
        f"WHERE t.date LIKE ? AND t.is_confirmed=1 AND {_NON_SPEND_TYPES_SQL} AND {vis_clause_t}{account_clause}",
        (pattern, pattern, year_pattern) + vis_args_t + account_args,
    )
    by_category = fetchall(
        'SELECT c.id, c.name, c.icon, c.color, c.budget_monthly, c.budget_annual, '
        'COALESCE(SUM(CASE WHEN t.date LIKE ? THEN ABS(t.amount) ELSE 0 END),0) AS spent, '
        'COALESCE(SUM(ABS(t.amount)),0) AS spent_year '
        'FROM transactions t JOIN categories c ON c.id = t.category_id '
        f"WHERE t.date LIKE ? AND t.amount<0 AND t.is_confirmed=1 AND {_NON_SPEND_TYPES_SQL} AND {vis_clause_t}{account_clause} "
        'GROUP BY c.id ORDER BY spent DESC',
        (pattern, year_pattern) + vis_args_t + account_args,
    )
    by_destination = fetchall(
        'SELECT t.destination, COALESCE(SUM(ABS(t.amount)),0) AS total FROM transactions t '
        'LEFT JOIN categories c ON c.id = t.category_id '
        f"WHERE t.date LIKE ? AND t.amount<0 AND t.is_confirmed=1 AND {_NON_SPEND_TYPES_SQL} AND {vis_clause_t}{account_clause} "
        'GROUP BY t.destination',
        (pattern,) + vis_args_t + account_args,
    )
    return {
        'month': month,
        'total_expenses': totals['total_expenses'],
        'total_income': totals['total_income'],
        'total_expenses_year': totals['total_expenses_year'],
        'total_income_year': totals['total_income_year'],
        'byCategory': by_category,
        'byDestination': by_destination,
        'previousMonth': previous_month,
        'previousYearSameMonth': previous_year_same_month,
    }


@router.get('/api/reports/top-merchants')
def report_top_merchants(request: Request):
    month = request.query_params.get('month') or datetime.utcnow().strftime('%Y-%m')
    limit = ensure_int(request.query_params.get('limit')) or 10
    account_id = ensure_int(request.query_params.get('accountId'))
    return _report_top_merchants_data(request, month, limit, account_id)


def _report_top_merchants_data(request: Request, month: str, limit: int, account_id: Optional[int]) -> List[Dict[str, Any]]:
    pattern = f'{month}%'
    vis_clause_t, vis_args_t = access.transaction_visibility(access.get_current_person(request), alias='t')
    account_clause = ' AND t.account_id = ?' if account_id else ''
    account_args = (account_id,) if account_id else ()
    rows = fetchall(
        'SELECT t.merchant_name, COUNT(*) AS occurrences, COALESCE(SUM(ABS(t.amount)),0) AS total '
        'FROM transactions t LEFT JOIN categories c ON c.id = t.category_id '
        f"WHERE t.date LIKE ? AND t.amount<0 AND t.is_confirmed=1 AND t.merchant_name IS NOT NULL "
        f"AND {_NON_SPEND_TYPES_SQL} AND {vis_clause_t}{account_clause} "
        'GROUP BY t.merchant_name ORDER BY total DESC LIMIT ?',
        (pattern,) + vis_args_t + account_args + (limit,),
    )
    return rows


@router.get('/api/reports/trend')
def report_trend(request: Request):
    months = ensure_int(request.query_params.get('months')) or 6
    account_id = ensure_int(request.query_params.get('accountId'))
    return _report_trend_data(request, months, account_id)


def _report_trend_data(request: Request, months: int, account_id: Optional[int]) -> List[Dict[str, Any]]:
    vis_clause_t, vis_args_t = access.transaction_visibility(access.get_current_person(request), alias='t')
    account_clause = ' AND t.account_id = ?' if account_id else ''
    account_args = (account_id,) if account_id else ()
    rows = fetchall(
        "SELECT strftime('%Y-%m', t.date) AS month, "
        "COALESCE(SUM(CASE WHEN t.amount<0 AND t.destination='family' THEN ABS(t.amount) ELSE 0 END),0) AS family, "
        "COALESCE(SUM(CASE WHEN t.amount<0 AND t.destination!='family' THEN ABS(t.amount) ELSE 0 END),0) AS personal, "
        "COALESCE(SUM(CASE WHEN t.amount>0 THEN t.amount ELSE 0 END),0) AS income "
        "FROM transactions t LEFT JOIN categories c ON c.id = t.category_id "
        f"WHERE t.is_confirmed=1 AND {_NON_SPEND_TYPES_SQL} AND {vis_clause_t}{account_clause} "
        "GROUP BY strftime('%Y-%m', t.date) ORDER BY month DESC LIMIT ?",
        vis_args_t + account_args + (months,),
    )
    return list(reversed(rows))


@router.get('/api/reports/pivot')
def report_pivot(request: Request):
    """Pivot categoria x mese per la tabella pivot in Report: righe = categorie
    di spesa, colonne = ultimi N mesi, celle = totale speso in quel mese per
    quella categoria. Endpoint separato da report_trend (che aggrega per
    destinazione family/personal, non per categoria)."""
    months_n = ensure_int(request.query_params.get('months')) or 6
    vis_clause_t, vis_args_t = access.transaction_visibility(access.get_current_person(request), alias='t')
    account_id = ensure_int(request.query_params.get('accountId'))
    account_clause = ' AND t.account_id = ?' if account_id else ''
    account_args = (account_id,) if account_id else ()

    # Elenco fisso degli ultimi N mesi (piu' vecchio per primo): serve per
    # avere colonne stabili anche per i mesi senza spese in una data
    # categoria, che la GROUP BY sotto altrimenti ometterebbe del tutto.
    today = datetime.utcnow()
    month_list = []
    y, m = today.year, today.month
    for _ in range(months_n):
        month_list.append(f'{y:04d}-{m:02d}')
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    month_list.reverse()
    earliest = f'{month_list[0]}-01'

    rows = fetchall(
        "SELECT c.id, c.name, c.icon, c.color, strftime('%Y-%m', t.date) AS month, "
        'COALESCE(SUM(ABS(t.amount)),0) AS total '
        'FROM transactions t JOIN categories c ON c.id = t.category_id '
        f"WHERE t.amount<0 AND t.is_confirmed=1 AND {_NON_SPEND_TYPES_SQL} AND t.date >= ? AND {vis_clause_t}{account_clause} "
        "GROUP BY c.id, month",
        (earliest,) + vis_args_t + account_args,
    )

    by_category: Dict[int, Dict[str, Any]] = {}
    for r in rows:
        cat = by_category.setdefault(r['id'], {
            'id': r['id'], 'name': r['name'], 'icon': r['icon'], 'color': r['color'],
            'totals': {mo: 0.0 for mo in month_list}, 'total': 0.0,
        })
        cat['totals'][r['month']] = r['total']
        cat['total'] += r['total']

    result_rows = sorted(by_category.values(), key=lambda c: c['total'], reverse=True)
    return {'months': month_list, 'rows': result_rows}


def _persons_and_family(on_date: str, date_args: Tuple[str, ...]) -> Dict[str, Any]:
    """Speso per se' / per la famiglia di ogni persona, riepilogo famiglia e
    chi deve cosa: le condizioni sono quelle di analysis_rules."""
    def total(kind: str, person_id: Optional[int] = None) -> float:
        where, args = analysis_rules.clause(kind, person_id)
        row = fetchone(f'SELECT COALESCE(SUM({analysis_rules.counted()}),0) AS v FROM transactions WHERE {on_date} AND {where}', date_args + args)
        return round(row['v'], 2)

    persons = [
        {
            **p,
            'ownSpent': total('own', p['id']),
            'familySpent': total('family_person', p['id']),
            'fromShared': total('shared_personal', p['id']),
        }
        for p in fetchall('SELECT id, name, color FROM persons ORDER BY id')
    ]
    family = {'income': total('family_in'), 'expenses': total('family_out')} if persons else {'income': 0.0, 'expenses': 0.0}
    # Con due persone e famiglia divisa a meta', chi ha messo meno deve
    # all'altro meta' della differenza. Quanto ha messo e' lo speso per la
    # famiglia meno le spese personali pagate con i soldi del conto comune.
    debt = None
    if len(persons) == 2:
        def net(p: Dict[str, Any]) -> float:
            return p['familySpent'] - p['fromShared']

        debtor, creditor = sorted(persons, key=net)
        diff = net(creditor) - net(debtor)
        if diff > 0.01:
            debt = {'debtor': debtor['name'], 'creditor': creditor['name'], 'amount': round(diff / 2, 2)}
    return {'persons': persons, 'family': family, 'debt': debt}


def _visible_persons(request: Request, data: Dict[str, Any]) -> Dict[str, Any]:
    """Il debito usa i totali di tutti, ma il dettaglio di un'altra persona non
    deve essere visibile: si espone solo la card di quella corrente."""
    current = access.get_current_person(request)
    if current:
        data['persons'] = [p for p in data['persons'] if p['id'] == current['id']]
    return data


@router.get('/api/reports/balance')
def report_balance(request: Request):
    month = request.query_params.get('month') or datetime.utcnow().strftime('%Y-%m')
    period = request.query_params.get('period') or 'month'
    pattern = '%' if period == 'all' else f'{month}%'
    return {'month': month, 'period': period, **_visible_persons(request, _persons_and_family('date LIKE ?', (pattern,)))}


@router.get('/api/reports/analysis')
def report_analysis(request: Request):
    """Tutti i dati della pagina Analisi con un solo filtro. 'period' e' un
    mese (YYYY-MM), un anno (YYYY), 'all' oppure un intervallo di giorni
    (YYYY-MM-DD..YYYY-MM-DD, estremi compresi)."""
    params = request.query_params
    period = params.get('period') or datetime.utcnow().strftime('%Y-%m')
    days = re.fullmatch(r'(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})', period)
    if days and days[1] <= days[2]:
        on_date, date_args = 'date BETWEEN ? AND ?', (days[1], days[2])
    elif re.fullmatch(r'\d{4}(-(0[1-9]|1[0-2]))?|all', period):
        on_date, date_args = 'date LIKE ?', ('%' if period == 'all' else f'{period}%',)
    else:
        raise HTTPException(status_code=400, detail='Periodo non valido')

    vis, vis_args = access.transaction_visibility(access.get_current_person(request), alias='t')
    extra, extra_args = [vis], list(vis_args)
    if account_id := ensure_int(params.get('accountId')):
        extra.append('t.account_id = ?')
        extra_args.append(account_id)
    if person_id := ensure_int(params.get('personId')):
        extra.append('t.paid_by_person_id = ?')
        extra_args.append(person_id)
    if (destination := params.get('destination')) in ('family', 'personal', 'split'):
        extra.append('t.destination = ?')
        extra_args.append(destination)

    def where(kind: str) -> str:
        return analysis_rules.clause(kind, prefix='t')[0] + ' AND ' + ' AND '.join(extra)

    def totals(condition: str, args: Tuple[str, ...]) -> Dict[str, float]:
        out = {}
        for key, kind in (('income', 'income'), ('expenses', 'expense')):
            row = fetchone(
                f'SELECT COALESCE(SUM({analysis_rules.counted("t")}),0) AS v FROM transactions t WHERE t.{condition} AND {where(kind)}',
                (*args, *extra_args),
            )
            out[key] = round(row['v'], 2)
        return out

    previous = last_year = None
    if len(period) == 7:
        year, month = int(period[:4]), int(period[5:])
        previous = totals('date LIKE ?', ((datetime(year, month, 1) - timedelta(days=1)).strftime('%Y-%m') + '%',))
        last_year = totals('date LIKE ?', (f'{year - 1}-{period[5:]}%',))
    elif len(period) == 4:
        previous = totals('date LIKE ?', (f'{int(period) - 1}%',))

    budget = {7: 'c.budget_monthly', 4: 'c.budget_annual'}.get(len(period), 'NULL')
    by_category = fetchall(
        f'SELECT c.id, c.name, c.icon, c.color, {budget} AS budget, SUM({analysis_rules.counted("t")}) AS total '
        'FROM transactions t LEFT JOIN categories c ON c.id = t.category_id '
        f"WHERE t.{on_date} AND {where('expense')} GROUP BY c.id ORDER BY total DESC",
        (*date_args, *extra_args),
    )
    by_merchant = fetchall(
        f'SELECT t.merchant_name AS name, COUNT(*) AS count, SUM({analysis_rules.counted("t")}) AS total FROM transactions t '
        f"WHERE t.{on_date} AND t.merchant_name IS NOT NULL AND {where('expense')} "
        'GROUP BY t.merchant_name ORDER BY total DESC LIMIT 15',
        (*date_args, *extra_args),
    )
    # Andamento: i 12 mesi che finiscono con il periodo scelto; con un
    # intervallo di giorni, solo quelli compresi nell'intervallo.
    end = period if len(period) == 7 else f'{period}-12' if len(period) == 4 else '9999-12'
    bound, bound_args = (f't.{on_date}', date_args) if days else ('substr(t.date,1,7) <= ?', (end,))
    trend = fetchall(
        "SELECT substr(t.date,1,7) AS month, "
        f"SUM(CASE WHEN {where('expense')} AND t.destination = 'family' THEN {analysis_rules.counted("t")} ELSE 0 END) AS family, "
        f"SUM(CASE WHEN {where('expense')} AND COALESCE(t.destination,'') != 'family' THEN {analysis_rules.counted("t")} ELSE 0 END) AS personal, "
        f"SUM(CASE WHEN {where('income')} THEN {analysis_rules.counted("t")} ELSE 0 END) AS income "
        f'FROM transactions t WHERE {bound} '
        'GROUP BY month HAVING family + personal + income > 0 ORDER BY month DESC LIMIT 12',
        (*extra_args, *extra_args, *extra_args, *bound_args),
    )
    return {
        'period': period,
        'totals': totals(on_date, date_args),
        'previous': previous,
        'lastYear': last_year,
        'byCategory': by_category,
        'byMerchant': by_merchant,
        'trend': list(reversed(trend)),
        **_visible_persons(request, _persons_and_family(on_date, date_args)),
    }


@router.get('/api/reports/compare')
def report_compare(request: Request):
    """Confronto fra due periodi qualsiasi, ciascuno da un mese a un mese
    compresi: aFrom/aTo e bFrom/bTo in formato YYYY-MM."""
    params = request.query_params
    ranges = {side: (params.get(f'{side}From') or '', params.get(f'{side}To') or '') for side in ('a', 'b')}
    for start, end in ranges.values():
        if not all(re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', m) for m in (start, end)) or start > end:
            raise HTTPException(status_code=400, detail='Periodo non valido')

    vis, vis_args = access.transaction_visibility(access.get_current_person(request), alias='t')
    extra, extra_args = [vis], list(vis_args)
    if account_id := ensure_int(params.get('accountId')):
        extra.append('t.account_id = ?')
        extra_args.append(account_id)
    if person_id := ensure_int(params.get('personId')):
        extra.append('t.paid_by_person_id = ?')
        extra_args.append(person_id)
    if (destination := params.get('destination')) in ('family', 'personal', 'split'):
        extra.append('t.destination = ?')
        extra_args.append(destination)

    def side(start: str, end: str) -> Dict[str, Any]:
        def select(columns: str, kind: str, group: str = '') -> List[Dict[str, Any]]:
            condition = analysis_rules.clause(kind, prefix='t')[0] + ' AND ' + ' AND '.join(extra)
            return fetchall(
                f'SELECT {columns} FROM transactions t LEFT JOIN categories c ON c.id = t.category_id '
                f'WHERE substr(t.date,1,7) BETWEEN ? AND ? AND {condition} {group}',
                (start, end, *extra_args),
            )

        total = f'COALESCE(SUM({analysis_rules.counted("t")}),0) AS total'
        return {
            'from': start,
            'to': end,
            'income': round(select(total, 'income')[0]['total'], 2),
            'expenses': round(select(total, 'expense')[0]['total'], 2),
            'byCategory': select(f'c.id, c.name, c.icon, {total}', 'expense', 'GROUP BY c.id'),
        }

    return {name: side(*months) for name, months in ranges.items()}


@router.get('/api/reports/subscriptions')
def report_subscriptions(request: Request):
    vis_clause_t, vis_args_t = access.transaction_visibility(access.get_current_person(request), alias='t')
    rows = fetchall(
        'SELECT t.merchant_name, ABS(t.amount) AS amount, COUNT(*) AS occurrences, MAX(t.date) AS last_date '
        'FROM transactions t LEFT JOIN categories c ON c.id = t.category_id '
        f"WHERE t.amount<0 AND t.is_confirmed=1 AND t.merchant_name IS NOT NULL "
        f"AND {_NON_SPEND_TYPES_SQL} AND {vis_clause_t} "
        'GROUP BY t.merchant_name, ROUND(ABS(t.amount),0) HAVING occurrences>=2 ORDER BY amount DESC',
        vis_args_t,
    )
    total_monthly = sum(row['amount'] for row in rows)
    return {'subscriptions': rows, 'totalMonthly': total_monthly}


@router.post('/api/reports/balance/{month}/settle')
def report_balance_settle(month: str):
    return {'settled': True, 'month': month}


# Dimensioni disponibili nel report builder: 'select' e' anche l'espressione di
# GROUP BY (deve restare l'espressione grezza, non l'alias, perche' SQLite non
# accetta sempre un alias di SELECT dentro GROUP BY in presenza di funzioni
# come strftime). 'join' e' vuoto per le dimensioni gia' su transactions.
_REPORT_DIMENSIONS = {
    'category': {
        'select': "COALESCE(categories.name, 'Senza categoria')",
        'join': 'LEFT JOIN categories ON categories.id = transactions.category_id',
    },
    'project': {
        'select': "COALESCE(projects.name, 'Nessun progetto')",
        'join': 'LEFT JOIN projects ON projects.id = transactions.project_id',
    },
    'account': {
        'select': 'accounts.name',
        'join': 'JOIN accounts ON accounts.id = transactions.account_id',
    },
    'person': {
        'select': "COALESCE(persons.name, 'Non specificato')",
        'join': 'LEFT JOIN persons ON persons.id = transactions.paid_by_person_id',
    },
    'destination': {
        'select': 'transactions.destination',
        'join': '',
    },
    'month': {
        'select': "strftime('%Y-%m', transactions.date)",
        'join': '',
    },
    'day': {
        'select': 'transactions.date',
        'join': '',
    },
    'merchant': {
        'select': "COALESCE(transactions.merchant_name, transactions.description_raw, 'Sconosciuto')",
        'join': '',
    },
}
_REPORT_METRICS = {'sum', 'count', 'avg'}


def _report_joins(dimensions: List[str]) -> List[str]:
    return list(dict.fromkeys(_REPORT_DIMENSIONS[d]['join'] for d in dimensions if _REPORT_DIMENSIONS[d]['join']))


def _report_filters(filters_in: Dict[str, Any]) -> Tuple[List[str], List[Any]]:
    where = []
    args: List[Any] = []
    if date_from := filters_in.get('dateFrom'):
        where.append('transactions.date >= ?')
        args.append(date_from)
    if date_to := filters_in.get('dateTo'):
        where.append('transactions.date <= ?')
        args.append(date_to)
    if account_id := ensure_int(filters_in.get('accountId')):
        where.append('transactions.account_id = ?')
        args.append(account_id)
    if category_id := ensure_int(filters_in.get('categoryId')):
        where.append('transactions.category_id = ?')
        args.append(category_id)
    if project_id := ensure_int(filters_in.get('projectId')):
        where.append('transactions.project_id = ?')
        args.append(project_id)
    if person_id := ensure_int(filters_in.get('personId')):
        where.append('transactions.paid_by_person_id = ?')
        args.append(person_id)
    if destination := filters_in.get('destination'):
        where.append('transactions.destination = ?')
        args.append(destination)
    tx_type = filters_in.get('type')
    if tx_type == 'expense':
        where.append('transactions.amount < 0')
    elif tx_type == 'income':
        where.append('transactions.amount > 0')
    if filters_in.get('confirmedOnly'):
        where.append('transactions.is_confirmed = 1')
    return where, args


def report_row_clause(spec: Dict[str, Any]) -> Tuple[str, List[Any]]:
    """Condizione che seleziona le transazioni di una riga di un report:
    'spec' e' {'filters': filtri del report, 'values': {dimensione: etichetta}}."""
    values = {d: v for d, v in (spec.get('values') or {}).items() if d in _REPORT_DIMENSIONS}
    where, args = _report_filters(spec.get('filters') or {})
    for dimension, value in values.items():
        where.append(f"{_REPORT_DIMENSIONS[dimension]['select']} IS ?")
        args.append(value)
    sql = 'SELECT transactions.id FROM transactions ' + ' '.join(_report_joins(list(values)))
    if where:
        sql += ' WHERE ' + ' AND '.join(where)
    return f'transactions.id IN ({sql})', args


@router.post('/api/reports/query')
def report_query(payload: Dict[str, Any], request: Request):
    """Query generica per il report builder: dimensioni/filtri/metrica arrivano
    dal frontend, ma solo come CHIAVI whitelisted in _REPORT_DIMENSIONS/
    _REPORT_METRICS - i valori concreti (date, id, destination) restano sempre
    parametri bind, mai concatenati nella query. Max 2 dimensioni: oltre non
    aggiunge leggibilita' a una tabella/grafico pensato per essere letto a
    colpo d'occhio."""
    return _run_report_query(payload, request)


def _run_report_query(payload: Dict[str, Any], request: Request) -> List[Dict[str, Any]]:
    """Nucleo di report_query, estratto perche' riusato anche da /api/ai/chat:
    l'AI propone dimensions/metric/filters (sempre validati contro le stesse
    whitelist), non genera mai SQL direttamente (vedi ai_reports.build_query_intent_prompt)."""
    dimensions = [d for d in (payload.get('dimensions') or []) if d in _REPORT_DIMENSIONS][:2]
    if not dimensions:
        raise HTTPException(status_code=400, detail='Serve almeno una dimensione valida')
    metric = payload.get('metric') if payload.get('metric') in _REPORT_METRICS else 'sum'
    absolute = bool(payload.get('absolute'))
    filters_in = payload.get('filters') or {}

    joins = _report_joins(dimensions)
    where, args = _report_filters(filters_in)

    vis_clause, vis_args = access.transaction_visibility(access.get_current_person(request), alias='transactions')
    where.append(vis_clause)
    args.extend(vis_args)

    select_exprs = [f"{_REPORT_DIMENSIONS[d]['select']} AS dim{i}" for i, d in enumerate(dimensions)]
    group_exprs = [_REPORT_DIMENSIONS[d]['select'] for d in dimensions]
    amount_expr = 'ABS(transactions.amount)' if absolute else 'transactions.amount'
    metric_expr = {
        'sum': f'COALESCE(SUM({amount_expr}),0)',
        'count': 'COUNT(*)',
        'avg': f'COALESCE(AVG({amount_expr}),0)',
    }[metric]

    sql = f"SELECT {', '.join(select_exprs)}, {metric_expr} AS value FROM transactions " + ' '.join(joins)
    if where:
        sql += ' WHERE ' + ' AND '.join(where)
    sql += f" GROUP BY {', '.join(group_exprs)} ORDER BY value DESC"

    rows = fetchall(sql, tuple(args))
    return [
        {**{f'dim{i}': row[f'dim{i}'] for i in range(len(dimensions))}, 'value': row['value']}
        for row in rows
    ]


@router.get('/api/reports/custom')
def list_saved_reports():
    rows = fetchall('SELECT * FROM saved_reports ORDER BY updated_at DESC')
    for row in rows:
        row['config'] = json.loads(row.pop('config_json'))
    return rows


@router.post('/api/reports/custom')
def create_saved_report(payload: Dict[str, Any]):
    name = (payload.get('name') or '').strip()
    if not name:
        raise HTTPException(status_code=400, detail='Nome obbligatorio')
    cursor = db.conn.execute(
        'INSERT INTO saved_reports (name, config_json) VALUES (?, ?)',
        (name, json.dumps(payload.get('config') or {})),
    )
    db.conn.commit()
    row = fetchone('SELECT * FROM saved_reports WHERE id = ?', (cursor.lastrowid,))
    row['config'] = json.loads(row.pop('config_json'))
    return JSONResponse(status_code=201, content=row)


@router.put('/api/reports/custom/{report_id}')
def update_saved_report(report_id: int, payload: Dict[str, Any]):
    existing = fetchone('SELECT * FROM saved_reports WHERE id = ?', (report_id,))
    if existing is None:
        raise HTTPException(status_code=404, detail='Not found')
    name = (payload.get('name') or existing['name']).strip()
    config = payload.get('config') if 'config' in payload else json.loads(existing['config_json'])
    execute(
        "UPDATE saved_reports SET name = ?, config_json = ?, updated_at = (datetime('now')) WHERE id = ?",
        (name, json.dumps(config), report_id),
    )
    row = fetchone('SELECT * FROM saved_reports WHERE id = ?', (report_id,))
    row['config'] = json.loads(row.pop('config_json'))
    return row


@router.delete('/api/reports/custom/{report_id}')
def delete_saved_report(report_id: int):
    execute('DELETE FROM saved_reports WHERE id = ?', (report_id,))
    return JSONResponse(status_code=204, content=None)
