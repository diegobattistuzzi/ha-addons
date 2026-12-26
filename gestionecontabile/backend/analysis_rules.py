"""Regole di calcolo di entrate e uscite, in un solo punto: le usano sia i
totali (Analisi, Bilancio) sia l'elenco Transazioni, cosi' cliccando un numero
si vedono esattamente i movimenti che lo compongono."""
from typing import Optional, Tuple

_TYPES = "(SELECT id FROM categories WHERE type IN ({}))"


def clause(kind: str, person_id: Optional[int] = None, prefix: str = '') -> Tuple[str, tuple]:
    """Condizione SQL su transactions (sempre e solo movimenti confermati).

    - 'income' / 'expense': entrate / uscite reali, senza trasferimenti e saldi iniziali;
    - 'family_in' / 'family_out': come sopra, solo destinazione famiglia;
    - 'own': speso per se' da una persona (uscite dai suoi conti personali non
      marcate famiglia, trasferimenti esclusi);
    - 'family_person': speso per la famiglia da una persona (uscite dai suoi
      conti personali marcate famiglia, trasferimenti compresi).
    """
    p = f'{prefix}.' if prefix else ''

    def not_of(types: str) -> str:
        return f'({p}category_id IS NULL OR {p}category_id NOT IN {_TYPES.format(types)})'

    non_spend = not_of("'transfer', 'opening_balance'")
    sign = f"{p}amount > 0" if kind in ('income', 'family_in') else f"{p}amount < 0"
    parts = [f'{p}is_confirmed = 1', sign]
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
    else:
        raise ValueError(f'kind sconosciuto: {kind}')
    return ' AND '.join(parts), args
