"""Regole di calcolo di entrate e uscite, in un solo punto: le usano sia i
totali (Analisi, Bilancio) sia l'elenco Transazioni, cosi' cliccando un numero
si vedono esattamente i movimenti che lo compongono."""
from typing import Optional, Tuple

_TYPES = "(SELECT id FROM categories WHERE type IN ({}))"


def counted(prefix: str = '') -> str:
    """Quanto di un movimento conta come entrata o spesa (sempre >= 0): di una
    spesa rimborsabile si toglie la parte da rimborsare, di un accredito si
    toglie la parte che chiude dei rimborsi."""
    p = f'{prefix or "transactions"}.'
    return (
        f'(CASE WHEN {p}amount > 0 THEN MAX({p}amount - COALESCE((SELECT SUM(MIN(COALESCE(_r.reimbursement_amount, ABS(_r.amount)), ABS(_r.amount))) '
        f'FROM transactions _r WHERE _r.reimbursed_by_id = {p}id AND _r.is_reimbursable = 1), 0), 0) '
        f'ELSE ABS({p}amount) - (CASE WHEN {p}is_reimbursable = 1 THEN '
        f'MIN(COALESCE({p}reimbursement_amount, ABS({p}amount)), ABS({p}amount)) ELSE 0 END) END)'
    )


def clause(kind: str, person_id: Optional[int] = None, prefix: str = '') -> Tuple[str, tuple]:
    """Condizione SQL su transactions (sempre e solo movimenti confermati).

    - 'income' / 'expense': entrate / uscite reali, senza trasferimenti e saldi iniziali;
    - 'family_in' / 'family_out': come sopra, solo destinazione famiglia;
    - 'own': speso per se' da una persona (uscite dai suoi conti personali non
      marcate famiglia, trasferimenti esclusi);
    - 'family_person': speso per la famiglia da una persona (uscite dai suoi
      conti personali marcate famiglia, trasferimenti compresi);
    - 'shared_personal': spese personali di una persona pagate da un conto
      comune (un prelievo dal fondo, da scalare da quanto ha messo);
    - 'other_out': uscite non destinate alla famiglia (colonna "personali"
      dell'andamento).
    """
    p = f'{prefix}.' if prefix else ''

    def not_of(types: str) -> str:
        return f'({p}category_id IS NULL OR {p}category_id NOT IN {_TYPES.format(types)})'

    non_spend = not_of("'transfer', 'opening_balance'")
    sign = f"{p}amount > 0" if kind in ('income', 'family_in') else f"{p}amount < 0"
    parts = [f'{p}is_confirmed = 1', sign, f'{counted(prefix)} > 0.005']
    args: tuple = ()
    if kind in ('income', 'expense'):
        parts.append(non_spend)
    elif kind in ('family_in', 'family_out'):
        parts += [non_spend, f"{p}destination = 'family'"]
    elif kind in ('own', 'family_person'):
        if kind == 'own':
            parts += [non_spend, f"COALESCE({p}destination, '') != 'family'"]
        else:
            parts += [not_of("'opening_balance'"), f"{p}destination = 'family'"]
        parts.append(
            f"EXISTS (SELECT 1 FROM accounts _a WHERE _a.id = {p}account_id AND _a.ownership = 'personal' "
            f'AND COALESCE(_a.owner_id, {p}paid_by_person_id) = ?)'
        )
        args = (person_id,)
    elif kind == 'shared_personal':
        parts += [
            non_spend, f"{p}destination = 'personal'", f'{p}paid_by_person_id = ?',
            f"EXISTS (SELECT 1 FROM accounts _a WHERE _a.id = {p}account_id AND _a.ownership = 'shared')",
        ]
        args = (person_id,)
    elif kind == 'other_out':
        parts += [non_spend, f"COALESCE({p}destination, '') != 'family'"]
    else:
        raise ValueError(f'kind sconosciuto: {kind}')
    return ' AND '.join(parts), args
