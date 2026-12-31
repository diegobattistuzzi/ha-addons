"""Test sui calcoli: saldi, carte di credito, rimborsi, riepilogo per persona e
import. Girano su un database temporaneo, mai su quello vero.

    pip install -r backend/requirements.txt
    python -m unittest discover -s tests
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

# Va impostata prima di importare il backend: apre il database all'import.
os.environ['DATA_DIR'] = tempfile.mkdtemp(prefix='casaspese-test-')
os.environ.pop('SUPERVISOR_TOKEN', None)
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient  # noqa: E402

from backend import db, statement_parsing  # noqa: E402
from backend.migrate import run_migrations  # noqa: E402
from backend.routers.accounts import _card_cycle  # noqa: E402
from backend.server import app  # noqa: E402

run_migrations()
MONTH = date.today().strftime('%Y-%m')
DAY = f'{MONTH}-01'


def _insert(table, **values):
    cursor = db.conn.execute(
        f'INSERT INTO {table} ({", ".join(values)}) VALUES ({", ".join("?" * len(values))})',
        tuple(values.values()),
    )
    db.conn.commit()
    return cursor.lastrowid


class Base(unittest.TestCase):
    def setUp(self):
        for table in ('transactions', 'accounts', 'persons'):
            db.conn.execute(f'DELETE FROM {table}')
        db.conn.commit()
        # Senza 'with': niente lifespan, quindi niente poller email o notifiche.
        self.client = TestClient(app)
        self.anna = _insert('persons', name='Anna', color='#000000')
        self.luca = _insert('persons', name='Luca', color='#111111')
        self.shared = self.account('Comune', 'shared')
        self.of_anna = self.account('Anna', 'personal', owner_id=self.anna)
        self.of_luca = self.account('Luca', 'personal', owner_id=self.luca)
        self.transfer = db.conn.execute("SELECT id FROM categories WHERE type = 'transfer'").fetchone()[0]

    def account(self, name, ownership, **extra):
        return _insert('accounts', name=name, bank='other', type=extra.pop('type', 'checking'), ownership=ownership, **extra)

    def tx(self, account_id, amount, destination='family', paid_by=None, **extra):
        return _insert(
            'transactions', date=DAY, amount=amount, description_raw='test', account_id=account_id,
            destination=destination, paid_by_person_id=paid_by, is_confirmed=extra.pop('is_confirmed', 1), **extra,
        )

    def balance(self):
        data = self.client.get('/api/reports/balance', params={'month': MONTH}).json()
        return {p['name']: p for p in data['persons']}, data['debt']


class SharedPersonalExpenses(Base):
    def test_reduces_what_the_person_put_in(self):
        self.tx(self.of_anna, -500, paid_by=self.anna, category_id=self.transfer)
        self.tx(self.of_luca, -500, paid_by=self.luca, category_id=self.transfer)
        self.tx(self.shared, -100, destination='personal', paid_by=self.anna)
        persons, debt = self.balance()
        self.assertEqual(persons['Anna']['familySpent'], 500)
        self.assertEqual(persons['Anna']['fromShared'], 100)
        self.assertEqual(persons['Luca']['fromShared'], 0)
        self.assertEqual(debt, {'debtor': 'Anna', 'creditor': 'Luca', 'amount': 50})

    def test_paying_it_back_settles_the_debt(self):
        self.tx(self.shared, -100, destination='personal', paid_by=self.anna)
        self.tx(self.of_anna, -100, paid_by=self.anna, category_id=self.transfer)
        self.assertIsNone(self.balance()[1])

    def test_ignores_drafts_family_expenses_and_personal_accounts(self):
        self.tx(self.shared, -10, destination='personal', paid_by=self.anna, is_confirmed=0)
        self.tx(self.shared, -20, paid_by=self.anna)
        self.tx(self.of_anna, -30, destination='personal', paid_by=self.anna)
        self.assertEqual(self.balance()[0]['Anna']['fromShared'], 0)

    def test_drill_down_lists_the_same_transactions(self):
        expected = self.tx(self.shared, -100, destination='personal', paid_by=self.anna)
        self.tx(self.shared, -20, paid_by=self.anna)
        rows = self.client.get(
            '/api/transactions', params={'analysis': 'shared_personal', 'analysisPerson': self.anna},
            headers={'x-person-id': str(self.anna)},
        ).json()
        self.assertEqual([r['id'] for r in rows], [expected])


class Reimbursements(Base):
    def test_reimbursed_amount_is_neither_expense_nor_income(self):
        expense = self.tx(self.of_anna, -100, destination='personal', paid_by=self.anna, is_reimbursable=1, reimbursement_amount=80)
        income = self.tx(self.of_anna, 80, destination='personal', paid_by=self.anna)
        response = self.client.post(
            '/api/transactions/reimbursements', json={'action': 'reimbursed', 'ids': [expense], 'incomeId': income},
            headers={'x-person-id': str(self.anna)},
        )
        self.assertEqual(response.json(), {'updated': 1})
        data = self.client.get('/api/reports/analysis', params={'period': MONTH}).json()
        self.assertEqual(self.balance()[0]['Anna']['ownSpent'], 20)
        self.assertEqual(data['totals']['income'], 0)


class Dashboard(Base):
    def test_destination_filter(self):
        self.tx(self.shared, -10)
        self.tx(self.shared, -20, destination='personal', paid_by=self.anna)
        for destination, expected in (('family', 10), ('personal', 20), (None, 30)):
            params = {'period': MONTH, **({'destination': destination} if destination else {})}
            data = self.client.get('/api/reports/analysis', params=params, headers={'x-person-id': str(self.anna)}).json()
            self.assertEqual(data['totals']['expenses'], expected, destination)

    def test_date_range_includes_both_ends(self):
        ids = {day: self.tx(self.shared, -amount) for day, amount in (('2026-03-04', 1), ('2026-03-05', 2), ('2026-04-10', 4), ('2026-04-11', 8))}
        for day, tx_id in ids.items():
            db.conn.execute('UPDATE transactions SET date = ? WHERE id = ?', (day, tx_id))
        db.conn.commit()
        data = self.client.get('/api/reports/analysis', params={'period': '2026-03-05..2026-04-10'}).json()
        self.assertEqual(data['totals']['expenses'], 6)
        self.assertEqual([m['month'] for m in data['trend']], ['2026-03', '2026-04'])
        rows = self.client.get('/api/transactions', params={'dateFrom': '2026-03-05', 'dateTo': '2026-04-10'}).json()
        self.assertEqual(sorted(r['id'] for r in rows), [ids['2026-03-05'], ids['2026-04-10']])

    def test_report_row_leads_to_its_transactions(self):
        expected = self.tx(self.of_anna, -10, paid_by=self.anna)
        self.tx(self.of_luca, -20, paid_by=self.luca)
        headers = {'x-person-id': str(self.anna)}
        report = self.client.post('/api/reports/query', json={'dimensions': ['person', 'account'], 'filters': {'type': 'expense'}}, headers=headers).json()
        row = next(r for r in report if r['dim0'] == 'Anna')
        spec = {'filters': {'type': 'expense'}, 'values': {'person': row['dim0'], 'account': row['dim1']}}
        rows = self.client.get('/api/transactions', params={'reportRow': json.dumps(spec)}, headers=headers).json()
        self.assertEqual([r['id'] for r in rows], [expected])


class Accounts(Base):
    def test_card_cycle_waits_for_the_debit_day(self):
        card = {'type': 'credit_card', 'statement_day': 31, 'debit_day': 15, 'debit_months': None}
        self.assertEqual(_card_cycle(card, date(2026, 3, 14)), ('2026-01-31', '2026-03-15'))
        self.assertEqual(_card_cycle(card, date(2026, 3, 15)), ('2026-02-28', '2026-04-15'))

    def test_card_without_days_has_no_cycle(self):
        self.assertIsNone(_card_cycle({'type': 'credit_card', 'statement_day': None, 'debit_day': None}, date(2026, 3, 1)))


class Import(Base):
    def test_csv_with_debit_and_credit_columns(self):
        rows = statement_parsing.parse_rows_from_csv(
            'Data;Causale;Descrizione;Entrate;Uscite\n'
            '03/02/2026;Pagamento;Supermercato;;12,50\n'
            '04/02/2026;Accredito Bonifico;Stipendio;1.000,00;\n'.encode('utf-8')
        )
        self.assertEqual([(r['date'], r['amount']) for r in rows], [('2026-02-03', -12.5), ('2026-02-04', 1000.0)])
        self.assertIn('Supermercato', rows[0]['description'])


if __name__ == '__main__':
    unittest.main()
